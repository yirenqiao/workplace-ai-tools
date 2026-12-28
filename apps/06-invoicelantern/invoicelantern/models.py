"""Where the reading models are: inside the Windows version, or downloaded once (38 MB) from the pages of their authors."""
from __future__ import annotations

import os
import re
import time
from pathlib import Path

from ai_core.paths import models_dir

# the revisions are fixed and every file is compared with its SHA-256 before it is used
FILES = [
    {"repo": "PP-OCRv6_small_det_onnx", "revision": "28fe5895c24fd108c19eb3e8479f4ab385fbfc62", "name": "inference.onnx", "as": "det.onnx", "size": 9880512, "sha256": "d73e0058b7a8086bbd57f3d10b8bcd4ff95363f67e06e2762b5e814fe9c9410e"},
    {"repo": "PP-OCRv6_small_rec_onnx", "revision": "b8f84f0b80c529de40b4fbb3544b84fa7233a513", "name": "inference.onnx", "as": "rec.onnx", "size": 21159378, "sha256": "5435fd747c9e0efe15a96d0b378d5bd157e9492ed8fd80edf08f30d02fa24634"},
    {"repo": "PP-OCRv6_small_rec_onnx", "revision": "b8f84f0b80c529de40b4fbb3544b84fa7233a513", "name": "inference.yml", "as": "rec.yml", "size": 150579, "sha256": "ab078671bb49f06228eadccd34f1bb501e157f7a047095ffb943ba81512c77d1"},
    {"repo": "PP-LCNet_x1_0_doc_ori_onnx", "revision": "7330ab7039123e46af2dc03154b9969aa412c61d", "name": "inference.onnx", "as": "ori.onnx", "size": 6788069, "sha256": "af9a0a4f317ff0709ce752067807f819cb15d883f8ecad89f28df1c6ee2d9c92"},
]


def folder() -> Path:
    for place in (os.environ.get("INVOICELANTERN_MODELS"), Path(__file__).resolve().parent / "reading"):
        if place and (Path(place) / "rec.onnx").exists():
            return Path(place)
    return models_dir() / "invoicelantern"


def ready() -> bool:
    return all((folder() / f["as"]).exists() for f in FILES)


def items() -> list[dict]:
    """What the shared downloader needs: address, place, size, SHA-256."""
    base = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    place = models_dir() / "invoicelantern"
    place.mkdir(parents=True, exist_ok=True)
    return [{"url": f"{base}/PaddlePaddle/{f['repo']}/resolve/{f['revision']}/{f['name']}", "path": place / f["as"], "size": f["size"], "sha256": f["sha256"]} for f in FILES]


def fetch() -> None:
    """Downloads what is missing and waits for it: `python -m invoicelantern.models`."""
    from ai_core.download import Download
    if ready():
        return
    d = Download("reading", items())
    d.start()
    while d.state in ("queued", "running", "verifying"):
        time.sleep(.3)
    if not ready():
        raise SystemExit(f"download failed: {d.status()}")


def letters(text: str) -> list[str]:
    """The list of letters stands in the settings file of the model, one per line."""
    out = []
    for line in text.split("character_dict:\n", 1)[1].split("\n"):
        if not line.startswith("  - "):
            continue
        x = line[4:]
        if len(x) > 1 and x[0] == x[-1] == "'":
            x = x[1:-1].replace("''", "'")
        elif len(x) > 1 and x[0] == x[-1] == '"':
            x = re.sub(r"\\(.)", r"\1", x[1:-1])
        out.append(x)
    return out


def reader(threads: int | None = None):
    from .ocr import Reader
    return Reader(folder(), threads=threads)


if __name__ == "__main__":
    fetch()
    print(folder())
