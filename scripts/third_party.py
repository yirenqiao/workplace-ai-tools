"""Rewrites the Python table in THIRD_PARTY_NOTICES.md from the LICENSE files that are really installed.

Run it in the environment that will be shipped:  python scripts/third_party.py [--texts folder]
--texts also copies every licence text into the folder (used for the Windows package).
Stops with an error when a licence is unknown or not allowed.
"""
import argparse
import importlib.metadata as metadata
import re
import sys
from pathlib import Path

ROOTS = ["fastapi", "uvicorn", "httpx", "psutil", "keyring", "anthropic", "openai", "mcp", "jsonschema", "pypdf", "openpyxl", "olefile", "python-multipart", "llmfit", "onnxruntime", "numpy", "pillow", "pypdfium2", "sudachipy", "sudachidict-core"]
FILE = Path(__file__).resolve().parents[1] / "THIRD_PARTY_NOTICES.md"
MARKS = {"MIT": "Permission is hereby granted, free of charge", "Apache-2.0": "Apache License", "MPL-2.0": "Mozilla Public License",
         "BSD-3-Clause": "Redistribution and use in source and binary forms", "PSF-2.0": "PYTHON SOFTWARE FOUNDATION LICENSE"}
# These files quote the GPL, but nothing that is shipped falls under it. Each was read: see QUOTES_GPL in scripts/build_windows.py
QUOTES_GPL = {"numpy", "pillow", "pypdfium2"}
FORBIDDEN = re.compile(r"GNU (?:AFFERO |LESSER )?GENERAL PUBLIC LICENSE\s+Version \d", re.I)   # the title, not a mention


def licence(dist) -> tuple[str, list]:
    files = [f for f in dist.files or [] if re.search(r"licen[cs]e|copying|notice", str(f), re.I) and (".dist-info" in str(f) or str(f) == "onnxruntime/LICENSE")]
    texts = [(f, f.locate().read_text(encoding="utf-8", errors="replace")) for f in files]
    whole = "\n".join(t for _, t in texts)
    if FORBIDDEN.search(whole) and dist.name.lower() not in QUOTES_GPL:
        raise SystemExit(f"{dist.name}: GPL-family licence")
    kinds = [name for name, mark in MARKS.items() if mark.lower() in whole.lower()]
    if not kinds:
        raise SystemExit(f"{dist.name}: no licence text found, check it by hand")
    declared = dist.metadata.get("License-Expression")
    return declared or " / ".join(kinds), texts


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--texts", type=Path)
    args = parser.parse_args()
    found, queue = {}, list(ROOTS)
    while queue:
        name = re.split(r"[ ;<>=!\[(~]", queue.pop())[0].lower().replace("_", "-")
        try:
            dist = metadata.distribution(name)
        except metadata.PackageNotFoundError:
            continue    # only needed on another OS
        if name in found:
            continue
        kind, texts = licence(dist)
        url = next((u.split(",", 1)[1].strip() for u in dist.metadata.get_all("Project-URL") or []
                    if re.search(r"source|repository|github|homepage|code", u.split(",")[0], re.I)), dist.metadata.get("Home-page") or "")
        found[name] = f"| {dist.name} | {dist.version} | {kind} | {url} |"
        if args.texts:
            args.texts.mkdir(parents=True, exist_ok=True)
            for f, text in texts:
                (args.texts / f"{name}-{f.name}{'' if f.suffix else '.txt'}").write_text(text, encoding="utf-8")
        queue += [r for r in dist.requires or [] if "extra ==" not in r]
    table = "\n".join(["| Package | Version | Licence | Source |", "|---|---|---|---|", *(found[k] for k in sorted(found))])
    text = FILE.read_text(encoding="utf-8")
    begin, end = "<!-- python:begin -->", "<!-- python:end -->"
    FILE.write_text(text[:text.index(begin) + len(begin)] + "\n" + table + "\n" + text[text.index(end):], encoding="utf-8")
    print(f"{len(found)} packages", file=sys.stderr)


if __name__ == "__main__":
    main()
