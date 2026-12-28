"""Builds the double-click version of an app for Windows. Works on Windows, Linux and macOS.

    python scripts/build_windows.py localmind | helpdesk | ... (the names in scripts/apps.json)            (needs: pip install uv)

Result: dist/<App>-windows.zip with its own Python, so nothing has to be installed.
"""
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
PY = "3.13.9"
PY_URL = f"https://www.python.org/ftp/python/{PY}/python-{PY}-embed-amd64.zip"
PY_SHA = "91d828c2da3a029b41699e918674a0cb379c02cf20dab9c501306885f837402a"
# Licence files that quote the GPL although nothing here falls under it. Each was read; the phrase has to be there, or the build stops.
QUOTES_GPL = {
    "numpy": "GCC RUNTIME LIBRARY EXCEPTION",          # the runtime of the compiler inside OpenBLAS: the exception allows any licence for the program
    "pypdfium2": "GCC RUNTIME LIBRARY EXCEPTION",          # the same, and only in the builds for musl Linux
    "pillow": "The FreeType Project LICENSE",          # FreeType: the FreeType licence is chosen, not the GPL. xz: only liblzma (0BSD) is inside
}
BAT = """@echo off\r
cd /d "%~dp0"\r
title {name}\r
python\\python.exe -m {module} %*\r
if errorlevel 1 pause\r
"""
README = """{name} {version}

Start
  1. Right-click this zip and choose "Extract All".
  2. Double-click Start_{file}.bat in the extracted folder.
  3. The browser opens by itself. If it does not, open http://127.0.0.1:{port}/

If "Windows protected your PC" appears
  The program was made by one person and is not signed. Choose "More info", then "Run anyway".

Stop
  Close the black window.

Language
  English, Japanese or Chinese: choose at the top right of the screen.

Where the data is kept
  %LOCALAPPDATA%\\GenbaAI   (to uninstall, delete that folder and the extracted folder)

The user guides are the PDF files in the folder "manual".
"""


def reading_models(app: dict, module: str) -> Path | None:
    """InvoiceLantern reads pictures with models of 38 MB. They are not in git, but in the Windows version, so that it works without a network."""
    if not (ROOT / app["dir"] / module / "models.py").exists():
        return None
    sys.path[:0] = [str(ROOT / "packages/ai-core"), str(ROOT / app["dir"])]
    models = __import__(f"{module}.models", fromlist=["models"])
    folder = DIST / "reading"
    folder.mkdir(exist_ok=True)
    for f, item in zip(models.FILES, models.items()):
        path = folder / f["as"]
        if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != f["sha256"]:
            request = urllib.request.Request(item["url"], headers={"User-Agent": "build-script"})          # the default name of urllib is refused
            with urllib.request.urlopen(request, timeout=60) as reply:
                path.write_bytes(reply.read())
        if hashlib.sha256(path.read_bytes()).hexdigest() != f["sha256"]:
            path.unlink()
            raise SystemExit(f"{f['as']} does not match its checksum")
    return folder


def rust_engine(app: dict, module: str, site: Path, licences: Path) -> None:
    """StrataDB stores its data with an engine written in Rust. Where it cannot be built, the package uses its spare engine (SQLite) and says so."""
    script = ROOT / app["dir"] / "scripts/build_engine.py"
    if not script.exists():
        return
    try:
        subprocess.run([sys.executable, str(script), "--windows", "--out", str(site / module / "native")], check=True)
        shutil.copy(ROOT / app["dir"] / "engine/THIRD_PARTY.txt", licences / "stratadb-engine.txt")
    except (OSError, subprocess.CalledProcessError):
        print("NOTE: the Rust engine was not built (rustup target add x86_64-pc-windows-gnu, and gcc-mingw-w64-x86-64). The package uses SQLite instead.")


def main(module: str) -> None:
    app = json.loads((ROOT / "scripts/apps.json").read_text(encoding="utf-8"))[module]
    version = re.search(r'^version = "(.+)"', (ROOT / app["dir"] / "pyproject.toml").read_text(encoding="utf-8"), re.M)[1]
    DIST.mkdir(exist_ok=True)
    archive = DIST / PY_URL.rsplit("/", 1)[1]
    if not archive.exists():
        urllib.request.urlretrieve(PY_URL, archive)
    if hashlib.sha256(archive.read_bytes()).hexdigest() != PY_SHA:
        archive.unlink()
        raise SystemExit("the Python archive does not match its checksum")

    out = DIST / f"{app['file']}-{version}"
    shutil.rmtree(out, ignore_errors=True)
    python, site = out / "python", out / "python" / "Lib" / "site-packages"
    site.mkdir(parents=True)
    with zipfile.ZipFile(archive) as z:
        z.extractall(python)
    pth = next(python.glob("python*._pth"))
    # the embedded Python ignores .pth files, so the folders of pywin32 (needed by mcp) are listed here
    folders = ["Lib\\site-packages", "Lib\\site-packages\\win32", "Lib\\site-packages\\win32\\lib"]
    pth.write_text("\n".join([f"{pth.stem}.zip", ".", *folders, ""]), encoding="ascii")

    needs = []
    for project in ("packages/ai-core", app["dir"]):
        text = (ROOT / project / "pyproject.toml").read_text(encoding="utf-8")
        needs += re.findall(r'"([^"]+)"', re.search(r"^dependencies = \[(.+?)\]", text, re.M | re.S)[1])
    needs = [n for n in needs if n != "genba-ai-core"] + ["llmfit"]
    subprocess.run([sys.executable, "-m", "uv", "pip", "install", "--quiet", "--target", str(site), "--python-platform", "x86_64-pc-windows-msvc",
                    "--python-version", "3.13", "--only-binary", ":all:", "--no-compile-bytecode", *needs], check=True)
    # Parts of pywin32 that nothing here uses. adodbapi is LGPL, so it must not be in the package.
    for name in ("adodbapi", "pythonwin", "isapi", "win32comext", "win32/Demos", "win32/test", "win32com/demos", "win32com/test"):
        shutil.rmtree(site / name, ignore_errors=True)
    (site / "PyWin32.chm").unlink(missing_ok=True)
    for info in site.glob("pywin32-*.dist-info"):
        for name in ("adodbapi", "pythonwin", "isapi", "com/win32comext"):     # gitleaks:allow
            shutil.rmtree(info / "licenses" / name, ignore_errors=True)
    ignore = shutil.ignore_patterns("__pycache__", "native")
    shutil.copytree(ROOT / "packages/ai-core/ai_core", site / "ai_core", ignore=ignore)
    shutil.copytree(ROOT / app["dir"] / module, site / module, ignore=ignore)
    shutil.copytree(ROOT / "packages/ui", site / module / "ui", ignore=ignore)
    reading = reading_models(app, module)
    if reading:
        shutil.copytree(reading, site / module / "reading", dirs_exist_ok=True)

    (out / f"Start_{app['file']}.bat").write_bytes(BAT.format(name=app["name"], module=module).encode("ascii"))
    (out / "README.txt").write_text(README.format(version=version, **app), encoding="utf-8-sig", newline="\r\n")
    for name in ("LICENSE", "THIRD_PARTY_NOTICES.md"):
        shutil.copy(ROOT / name, out / name)
    licences = out / "licenses"
    licences.mkdir()
    shutil.copy(python / "LICENSE.txt", licences / "Python.txt")
    rust_engine(app, module, site, licences)
    for f in site.glob("onnxruntime/*"):          # this package keeps its licence beside its code
        if f.name in ("LICENSE", "ThirdPartyNotices.txt"):
            shutil.copy(f, licences / f"onnxruntime-{f.name}{'' if f.suffix else '.txt'}")
    for info in site.glob("*.dist-info"):
        for f in info.rglob("*"):
            if f.is_file() and re.search(r"licen[cs]e|copying|notice", str(f.relative_to(info)), re.I):
                text = f.read_text(encoding="utf-8", errors="replace")
                read = QUOTES_GPL.get(info.name.split("-")[0].lower())
                if re.search(r"GNU (?:AFFERO |LESSER )?GENERAL PUBLIC LICENSE\s+Version \d", text, re.I) and not (read and read.lower() in text.lower()):
                    raise SystemExit(f"GPL-family licence in the package: {f}")
                shutil.copy(f, licences / "-".join([info.name.split("-")[0], *f.relative_to(info).parts[1:-1], f.name + ("" if f.suffix else ".txt")]))
    manuals = sorted((DIST / "manual").glob(f"{app['file']}_*.pdf"))
    if manuals:
        (out / "manual").mkdir()
        for pdf in manuals:
            shutil.copy(pdf, out / "manual" / pdf.name)

    target = DIST / f"{app['file']}-windows.zip"
    target.unlink(missing_ok=True)
    with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as z:
        for f in sorted(out.rglob("*")):
            if f.is_file():
                z.write(f, os.path.join(out.name, f.relative_to(out)))
    print(f"{target}  {target.stat().st_size / 1e6:.0f} MB  sha256 {hashlib.sha256(target.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "localmind")
