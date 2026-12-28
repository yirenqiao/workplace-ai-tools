"""How often is a wrong old answer given? Three sets of questions, written by generative AI that had never seen this program.

    python scripts/quality.py [--vectors]        --vectors: with the real search model (downloaded before in the app)

a  used while the rules were written (no result, only a check that nothing gets worse)
b  measured once with the first rules, then used to repair them
c  measured once with the rules of that day: this is the result in the README. Afterwards three holes were closed.
"""
import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stratadb import match, memory  # noqa: E402

DAY = dt.date(2026, 12, 1)


def judge(rows, vectors=None):
    from ai_core.embed import similarity
    out, wrong = Counter(), []
    for x in rows:
        a = match.read(x["base"], x["lang"], DAY)
        for kind, q in [("same", q) for q in x["same"]] + [("different", d["q"]) for d in x["different"]]:
            c = match.compare(a, match.read(q, x["lang"], DAY))
            score = similarity(vectors[x["base"]], vectors[q]) if vectors else 1
            result = "used" if c["same"] and score >= memory.HIT else "asked" if not c["hard"] and score >= memory.ASK and max(map(len, c["words"])) <= 2 else "not"
            for lang in (x["lang"], "all"):
                out[lang, kind] += 1
                out[lang, kind, result] += 1
                out[lang, kind, "vector"] += score >= .95 and bool(vectors)
            if kind == "different" and result == "used":
                wrong.append((x["base"], q))
    return out, wrong


if __name__ == "__main__":
    core = None
    if "--vectors" in sys.argv:
        from ai_core import catalog
        from ai_core.core import Core
        core = Core("quality")
        shape = catalog.get("embeddinggemma-2")["pair"]
    for name in "abc":
        rows = json.loads((ROOT / f"tests/pairs/{name}.json").read_text(encoding="utf-8"))
        vectors = None
        if core:
            texts = sorted({q for x in rows for q in [x["base"], *x["same"], *(d["q"] for d in x["different"])]})
            vectors = dict(zip(texts, core.embedder._vectors([shape.replace("{text}", q) for q in texts])))
        out, wrong = judge(rows, vectors)
        for lang in ("ja", "zh", "en", "all"):
            n, d = out[lang, "same"], out[lang, "different"]
            print(f"{name} {lang:3}  same: used {out[lang, 'same', 'used']}/{n}, asked {out[lang, 'same', 'asked']}  |  different: WRONGLY used {out[lang, 'different', 'used']}/{d}, asked {out[lang, 'different', 'asked']}"
                  + (f"  |  vector alone (0.95): same {out[lang, 'same', 'vector']}, WRONGLY {out[lang, 'different', 'vector']}" if core else ""))
        for pair in wrong:
            print("   ", " | ".join(pair))
    if core:
        core.close()
