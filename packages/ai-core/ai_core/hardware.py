"""What this computer can do: CPU, memory, GPU, disk.

llmfit is used when it is installed; psutil and nvidia-smi are the fallback, so detection
never fails completely.
"""
from __future__ import annotations

import json
import os
import platform
import shutil
import subprocess
import sys
import sysconfig
import time
from pathlib import Path

import psutil

from .paths import models_dir

_NO_WINDOW = {"creationflags": 0x08000000} if sys.platform == "win32" else {}
GB = 1024 ** 3


def _run(cmd: list[str], timeout: float = 15) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=timeout, **_NO_WINDOW)
        return out.stdout.decode("utf-8", "replace") if out.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def llmfit_path() -> str | None:
    name = "llmfit.exe" if sys.platform == "win32" else "llmfit"
    folders = [Path(sysconfig.get_path("scripts")), Path(sys.executable).parent]
    folders += [Path(p) / "bin" for p in sys.path if p.endswith("site-packages")]
    for folder in folders:
        if (folder / name).is_file():
            return str(folder / name)
    return shutil.which("llmfit")


def llmfit_json(*args: str) -> dict:
    exe = llmfit_path()
    if not exe:
        return {}
    try:
        data = json.loads(_run([exe, *args, "--json"], timeout=30) or "{}")
        return data if isinstance(data, dict) else {}
    except ValueError:
        return {}


def _nvidia() -> list[dict]:
    exe = shutil.which("nvidia-smi")
    if not exe:
        return []
    out = _run([exe, "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"])
    gpus = []
    for line in out.splitlines():
        name, _, mem = line.rpartition(",")
        try:
            gpus.append({"name": name.strip(), "vram_gb": round(float(mem) / 1024, 1)})
        except ValueError:
            continue
    return gpus


def _cpu_name() -> str:
    if sys.platform == "win32":
        try:
            import winreg
            with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, r"HARDWARE\DESCRIPTION\System\CentralProcessor\0") as key:
                return str(winreg.QueryValueEx(key, "ProcessorNameString")[0]).strip()
        except OSError:
            pass
    try:
        for line in Path("/proc/cpuinfo").read_text(encoding="utf-8").splitlines():
            if line.startswith("model name"):
                return line.split(":", 1)[1].strip()
    except OSError:
        pass
    return platform.processor() or platform.machine()


def disk_speed(folder: Path | None = None, size_mb: int = 192) -> dict:
    """Sequential write and read speed in MB/s. The read bypasses the OS cache where possible."""
    folder = folder or models_dir()
    for old in folder.glob(".speedtest-*"):          # left behind when the app was killed in the middle of a test
        try:
            if time.time() - old.stat().st_mtime > 600:
                old.unlink()
        except OSError:
            pass
    path = folder / f".speedtest-{os.getpid()}"
    block = os.urandom(1024 * 1024)
    try:
        start = time.perf_counter()
        with open(path, "wb", buffering=0) as f:
            for _ in range(size_mb):
                f.write(block)
            os.fsync(f.fileno())
        write = size_mb / max(time.perf_counter() - start, 1e-6)
        start, cached = time.perf_counter(), True
        with open(path, "rb", buffering=0) as f:
            if hasattr(os, "posix_fadvise"):
                os.posix_fadvise(f.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
                cached = False
            start = time.perf_counter()
            while f.read(1024 * 1024):
                pass
        read = size_mb / max(time.perf_counter() - start, 1e-6)
        # On Windows the cache cannot be bypassed this way, so the write speed is reported for both.
        return {"write_mbps": round(write), "read_mbps": round(write if cached else read), "read_measured": not cached}
    except OSError:
        return {"write_mbps": None, "read_mbps": None, "read_measured": False}
    finally:
        path.unlink(missing_ok=True)


def detect() -> dict:
    mem = psutil.virtual_memory()
    fit = llmfit_json("system").get("system") or {}
    gpus = _nvidia()
    if not gpus:
        for gpu in fit.get("gpus") or []:
            vram = gpu.get("vram_gb") or gpu.get("gpu_vram_gb") or 0
            gpus.append({"name": gpu.get("name") or gpu.get("gpu_name") or "GPU", "vram_gb": round(float(vram), 1)})
    usage = shutil.disk_usage(models_dir())
    return {
        "os": f"{platform.system()} {platform.release()}",
        "cpu": fit.get("cpu_name") or _cpu_name(),
        "cores": psutil.cpu_count(logical=False) or os.cpu_count() or 1,
        "threads": os.cpu_count() or 1,
        "ram_gb": round(mem.total / GB, 1),
        "ram_free_gb": round(mem.available / GB, 1),
        "gpus": gpus,
        "disk_free_gb": round(usage.free / GB, 1),
        "source": "llmfit" if fit else "psutil",
    }
