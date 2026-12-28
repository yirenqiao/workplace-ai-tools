"""Keeps what the reader saw on a folder of test papers (letters, second readings, places) without the pictures, so that the rules
can be tested in a second and without the models:  python scripts/keep_letters.py <folder> <out.json.gz>
It prints no results: a set that is still closed stays closed."""
import contextlib
import gzip
import io
import json
import sys
from datetime import date
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent)]
import quality  # noqa: E402

if __name__ == "__main__":
    folder, out = Path(sys.argv[1]), Path(sys.argv[2])
    labels, looks = json.loads((folder / "labels.json").read_text(encoding="utf-8")), {}
    kind = next(iter(labels.values()))
    with contextlib.redirect_stdout(io.StringIO()):
        if "changed" in kind or "differences" in kind:
            paths = {f"{p.parent.name}/{p.name}": p for p in sorted(folder.glob("*/*")) if p.parent.name in labels}
            (quality.accounts if "changed" in kind else quality.orders)(folder, None, labels, False, looks)
        else:
            paths = {p.name: p for p in sorted((folder / "files").iterdir())}
            for name in paths:
                quality.one(paths[name], labels[name], date(2026, 12, 31), looks)
    data = {"labels": labels, "papers": {n: [quality.pack(p) for p in quality.pages(path)[0]] for n, path in paths.items()}, "looks": looks}
    out.write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), 9, mtime=0))
    print(out, len(paths), "files", round(out.stat().st_size / 1024), "KB")
