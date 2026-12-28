"""Builds the Rust engine for this computer, or for Windows from Linux and macOS.

    python scripts/build_engine.py             (needs Rust: https://rustup.rs/)
    python scripts/build_engine.py --windows   (needs also: rustup target add x86_64-pc-windows-gnu, and gcc-mingw-w64-x86-64)

Without it StrataDB works too, with the spare engine (SQLite).
"""
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
target = ["--target", "x86_64-pc-windows-gnu"] if "--windows" in sys.argv and sys.platform != "win32" else []
subprocess.run(["cargo", "build", "--release", "--locked", *target], cwd=ROOT / "engine", check=True)
built = ROOT / "engine/target" / (target[1] if target else "") / "release"
name = "stratadb.dll" if target or sys.platform == "win32" else "libstratadb.dylib" if sys.platform == "darwin" else "libstratadb.so"
out = Path(sys.argv[sys.argv.index("--out") + 1]) if "--out" in sys.argv else ROOT / "stratadb/native"
out.mkdir(parents=True, exist_ok=True)
shutil.copy(built / name, out / name)
print(out / name)
