"""What does the local model add? Asks it for every field that the rules did not find on the 60 kept test papers.

    python scripts/quality_ai.py          (uses the model that is set up on this PC; takes minutes)
"""
import gzip
import json
import tempfile
import time
from datetime import date
from pathlib import Path

import quality
from PIL import Image

from ai_core.core import Core
from ai_core.errors import AIError
from kamizero.ai import Ask
from kamizero.tray import Tray


def main() -> None:
    core = Core("kamizero")
    core.autostart()
    Tray.load_samples = lambda self: None
    tray = Tray(Path(tempfile.mkdtemp()))
    ask = Ask(core, tray)
    count = {"right": 0, "wrong": 0, "rightly nothing": 0, "not found": 0}
    papers, seconds = 0, 0.
    for kept in ("a", "b"):
        data = json.loads(gzip.decompress((Path(__file__).resolve().parents[1] / "tests" / "papers" / f"{kept}.json.gz").read_bytes()))
        for name, want in data["labels"].items():
            pid = tray.add(name if name.endswith(".pdf") else name + ".pdf", b"%PDF-")
            pages = [quality.unpack(p) for p in data["papers"][name]]
            for p in pages:
                p.image = Image.new("L", p.image.size)
            tray._keep(pid, pages, None)
            for _ in range(120):
                try:
                    t = time.time()
                    e = ask.find(pid)
                    break
                except AIError as exc:
                    if exc.code not in ("model_loading", "no_model"):          # it is being started
                        raise
                    time.sleep(1)
            if not e["asked"]:
                continue
            papers, seconds = papers + 1, seconds + time.time() - t
            for k in e["asked"]:
                got, wish = (e["found"].get(k) or {}).get("value"), want.get(k)
                kind = ("rightly nothing" if wish is None else "not found") if got is None else "right" if quality.same(k, got, wish) else "wrong"
                count[kind] += 1
                print(f"{kept} {name} {k}: {kind}  got {got!r}  want {wish!r}", flush=True)
    core.close()
    print(papers, "papers,", count, f"{seconds / max(1, papers):.0f} s per paper", date.today())


if __name__ == "__main__":
    main()
