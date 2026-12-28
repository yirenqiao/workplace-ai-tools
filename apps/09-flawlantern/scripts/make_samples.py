"""Packs two real reports of ZAP as the samples of this app: without the key of the practice shop, which was worth nothing after that run anyway, and without the
port and the folder of the PC on which it ran.

    python scripts/make_samples.py <report of the practice shop> [report of Juice Shop]
"""
import gzip
import json
import re
import sys
from pathlib import Path

OUT = Path(__file__).resolve().parents[1] / "flawlantern" / "sample_data"
for source, name in zip(sys.argv[1:], ("sample_shop", "sample_juice")):
    d = json.loads(Path(source).read_text(encoding="utf-8"))
    d = {k: d[k] for k in ("@programName", "@version", "@generated", "created", "site")}
    text = re.sub(r"X-Dojo-Key: [0-9a-f]+\\r\\n", "", json.dumps(d, ensure_ascii=False))
    text = re.sub(r"127\.0\.0\.1:\d+", "127.0.0.1:41000", text)          # the port of that run
    text = re.sub(r"(File &quot;)[^&]*(/flawlantern/shop\.py&quot;)", r"\1/srv/shop\2", text)          # an error page of the shop tells where the program lies
    assert "Dojo-Key" not in text
    (OUT / f"{name}.json.gz").write_bytes(gzip.compress(text.encode("utf-8"), 9, mtime=0))
    print(name, len(text), (OUT / f"{name}.json.gz").stat().st_size)
