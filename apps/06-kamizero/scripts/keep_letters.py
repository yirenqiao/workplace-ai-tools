"""Keeps what the reader saw on a folder of test papers (letters, second readings, places) without the pictures, so that the rules
can be tested in a second and without the models:  python scripts/keep_letters.py <folder> <out.json.gz>"""
import gzip
import json
import sys
from pathlib import Path

sys.path[:0] = [str(Path(__file__).resolve().parent)]
import quality  # noqa: E402


def pack(p) -> dict:
    return {"w": p.image.width, "h": p.image.height, "source": p.source, "turned": p.turned, "seals": [[round(float(x)) for x in s] for s in p.seals or []],
            "lines": [[x.text, round(x.sure, 3), [round(float(v), 1) for v in x.box], [[c.text, round(c.sure, 3), round(c.x, 4), [[o, round(s, 3)] for o, s in c.other[:3]]] for c in x.chars]] for x in p.lines]}


if __name__ == "__main__":
    folder, out = Path(sys.argv[1]), Path(sys.argv[2])
    labels = json.loads((folder / "labels.json").read_text(encoding="utf-8"))
    names = sorted(f.name for f in (folder / "files").iterdir())
    data = {"labels": labels, "papers": {n: [pack(p) for p in quality.pages(folder / "files" / n)[0]] for n in names}}
    out.write_bytes(gzip.compress(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode(), 9, mtime=0))
    print(out, round(out.stat().st_size / 1024), "KB")
