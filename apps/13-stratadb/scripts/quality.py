"""How often is a wrong old answer given? Sets of questions, written by generative AI that had never seen this program.

    python scripts/quality.py [--vectors] [name ...] [--out file.json]        --vectors: with the real search model (downloaded before in the app)
                                                                              --out: every pair with its result and its similarity

en_a   English: the rules were tuned with it
en_b   English: measured once with the rules of that day, then used to repair them
en_c   English: measured once with the finished rules. The results of en_b and en_c, as they came out, are in the README
a, b, c   Japanese, Chinese and some English, from the time before the English rules were rewritten. All three have been used since to repair the rules
"""
import datetime as dt
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from stratadb import match, memory  # noqa: E402

# "day" = when the questions are asked; "least" = how many rewordings the rules recognise today, "wrong" = its known errors, so that a change for the worse is noticed
SETS = {"en_a": {"day": dt.date(2026, 12, 14), "least": {"en": 58}}, "en_b": {"day": dt.date(2026, 12, 14), "least": {"en": 48}}, "en_c": {"day": dt.date(2026, 12, 14), "least": {"en": 66}, "wrong": 1},
        "a": {"day": dt.date(2026, 12, 1), "least": {"en": 56, "ja": 69, "zh": 19}},
        "b": {"day": dt.date(2026, 12, 1), "least": {"en": 41, "ja": 25, "zh": 10}}, "c": {"day": dt.date(2026, 12, 1), "least": {"en": 38, "ja": 60, "zh": 20}}}


def load(name):
    return json.loads((ROOT / f"tests/pairs/{name}.json").read_text(encoding="utf-8")), SETS[name]["day"]


def judge(rows, day, vectors=None, every=None):
    from ai_core.embed import similarity
    out, wrong = Counter(), []
    for x in rows:
        a = match.read(x["base"], x["lang"], day)
        for kind, q in [("same", q) for q in x["same"]] + [("different", d["q"]) for d in x["different"]]:
            c = match.compare(a, match.read(q, x["lang"], day))
            score = similarity(vectors[x["base"]], vectors[q]) if vectors else 1
            result = "used" if c["same"] and score >= memory.HIT else "asked" if not c["hard"] and score >= memory.ASK and max(map(len, c["words"])) <= 2 else "not"
            for lang in (x["lang"], "all"):
                out[lang, kind] += 1
                out[lang, kind, result] += 1
                out[lang, kind, "vector"] += score >= .95 and bool(vectors)
            if every is not None:
                every.append([x["base"], q, kind, result, round(score, 3), c["hard"] + c["soft"], c["words"]])
            if kind == "different" and result == "used":
                wrong.append((x["base"], q))
    return out, wrong


if __name__ == "__main__":
    core, every = None, []
    if "--vectors" in sys.argv:
        from ai_core import catalog
        from ai_core.core import Core
        core = Core("quality")
        shape = catalog.get("embeddinggemma-2")["pair"]
    for name in [x for x in sys.argv[1:] if x in SETS] or SETS:
        rows, day = load(name)
        vectors = None
        if core:
            texts = sorted({q for x in rows for q in [x["base"], *x["same"], *(d["q"] for d in x["different"])]})
            vectors = dict(zip(texts, core.embedder._vectors([shape.replace("{text}", q) for q in texts])))
        out, wrong = judge(rows, day, vectors, every)
        for lang in [x for x in ("en", "ja", "zh", "all") if out[x, "same"]]:
            n, d = out[lang, "same"], out[lang, "different"]
            print(f"{name:4} {lang:3}  same: used {out[lang, 'same', 'used']}/{n}, asked {out[lang, 'same', 'asked']}  |  different: WRONGLY used {out[lang, 'different', 'used']}/{d}, asked {out[lang, 'different', 'asked']}"
                  + (f"  |  vector alone (0.95): same {out[lang, 'same', 'vector']}, WRONGLY {out[lang, 'different', 'vector']}" if core else ""))
        for pair in wrong:
            print("   ", " | ".join(pair))
    if "--out" in sys.argv:
        Path(sys.argv[sys.argv.index("--out") + 1]).write_text(json.dumps(every, ensure_ascii=False, indent=0), encoding="utf-8")
    if core:
        core.close()
