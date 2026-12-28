"""How good is it really? Scores the answers and the contradictions with the models that are installed.

    python scripts/quality.py search  [A | B]                      which clause is found (needs only the search model)
    python scripts/quality.py answers [A | B]                      what is answered, and what is 「見つかりませんでした」
    python scripts/quality.py conflicts [samples | tuning1 | tuning2 | final]  contradictions between regulations

tests/questions.json and the companies in tests/conflicts were written by a generating AI that had not seen the program.
The rules were adjusted with half A, "samples", "tuning1" and "tuning2". Half B and "final" were only used at the end, once.
Everything is calculated for one fixed day, 22 December 2026.
"""
import json
import re
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

from ai_core.core import Core
from ai_core import regulation
from shirubase import conflicts
from shirubase.ask import Ask, day_of
from shirubase.checks import Checks
from shirubase.library import Library
from shirubase.search import Search

HERE = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 22)
what, part = sys.argv[1], (sys.argv[2:] or ["A" if sys.argv[1] != "conflicts" else "samples"])[0]


def norm(text: str) -> str:
    return re.sub(r"[\s,、。]", "", regulation.norm(text))


core = Core("shirubase")
library = Library(Path(tempfile.mkdtemp()) / "library.db", today=lambda: TODAY)
search = Search(core, library)
checks = Checks(core, library, search)
print("search by", "meaning" if core.embedder.available() else "words")

if what == "conflicts":
    gold = HERE / "tests/conflicts" / ("samples.json" if part == "samples" else f"{part}/gold.json")
    if part != "samples":
        library.remove_samples()
        for f in sorted(gold.parent.glob("*.md")):
            library.add(f.name, f.read_bytes())
    pair = lambda x: frozenset((regulation.norm(x[s]["doc"]), x[s]["clause"]) for s in "ab")        # noqa: E731
    data = json.loads(gold.read_text("utf-8"))
    right, near = {pair(x): x["topic"] for x in data["conflicts"]}, {pair(x) for x in data["near_misses"]}
    key = lambda c: frozenset((regulation.norm(c[s]["title"]), c[s]["no"]) for s in "ab")            # noqa: E731
    pairs = checks.pairs(checks._rows())
    chosen = {key(c) for c in pairs}
    print(f"{len(pairs)} pairs to read; {sum(k in chosen for k in right)} of {len(right)} real contradictions are among them, {sum(k in chosen for k in near)} of {len(near)} that only look like one", flush=True)
    core.runtime.start(core.settings["fast_model"] or "qwen3.5-4b")
    found, wrong, begin, log = set(), [], time.time(), []
    for c in pairs:
        r = conflicts.judge(core, c["a"], c["b"])
        log.append({"a": f"{c['a']['title']} {c['a']['heading']}", "b": f"{c['b']['title']} {c['b']['heading']}", "gold": key(c) in right, "near": key(c) in near, "score": round(c["score"], 3), **r})
        if r["conflict"] and r["exact"]:
            found.add(key(c)) if key(c) in right else wrong.append(log[-1])
    sure = [x for x in log if x["conflict"] and x["exact"] and x["score"] >= conflicts.SURE]
    print(f"「食い違い」: {sum(x['gold'] for x in sure)} real, {sum(not x['gold'] for x in sure)} wrong;  with 「疑い」: {len(found)} of {len(right)} real, {len(wrong)} wrong;  {(time.time() - begin) / max(1, len(pairs)):.0f} s for a pair")
    print("missed:", [t for k, t in right.items() if k not in found])
    for w in wrong:
        print("wrong:" if w["score"] >= conflicts.SURE else "wrong (疑い):", w["a"], "×", w["b"], "|", w["a_quote"], "|", w["b_quote"], "|", w["why"])
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(json.dumps(log, ensure_ascii=False, indent=1), "utf-8")
    core.close()
    sys.exit()

questions = [q for q in json.loads((HERE / "tests/questions.json").read_text("utf-8")) if q["half"] == part]
ask = Ask(core, library, search, checks)
score: dict[str, list] = {}
log = []
if what == "answers":
    core.runtime.start(core.settings["fast_model"] or "qwen3.5-4b")
for q in questions:
    scope = next((d["scope"] for d in library.all() if q["doc"] and d["number"] == q["doc"]), None)
    dept = "営業部" if scope is None or "営業部" in scope else scope[0]         # asked by somebody who may read the answer
    places = {(q["doc"], q["clause"]), *(tuple(x.split("|")) for x in q["also"])}
    row = score.setdefault(q["kind"], [0, 0, 0, 0])
    row[0] += 1
    if what == "search":
        hits = search.run(q["q"], library.in_force(dept, day_of(q["q"], TODAY)[0]), 5)["hits"]
        ranks = [i for i, h in enumerate(hits) if (h["number"], h["no"]) in places and (not q["version"] or h["number"] != q["doc"] or q["version"] in h["doc"])]
        row[1] += bool(ranks and ranks[0] == 0)
        row[2] += bool(ranks and ranks[0] < 3)
        row[3] += bool(ranks)
        if not ranks and q["kind"] != "missing":
            print("not found:", q["q"], "→", q["doc"], q["clause"], "| first:", hits[0]["doc"], hits[0]["heading"])
        continue
    events = list(ask.stream(q["q"], dept))
    text = "".join(e["text"] for e in events if e["type"] == "delta")
    kinds = {e["type"] for e in events}
    sources = next((e["sources"] for e in events if e["type"] == "sources"), [])
    checked = next((e for e in events if e["type"] == "checked"), None)
    says = "not_found" if "not_found" in kinds or "no_ai" in kinds else "answer"
    cited = [sources[n - 1] for n in checked["citations"] if n <= len(sources)] if checked else []
    ok = all(any(norm(a) in norm(text) for a in want.split("|")) for want in q["answer"]) and any((s["number"], s["no"]) in places for s in cited)
    good = says == "not_found" if q["kind"] == "missing" else says == "answer" and ok
    row[1] += good
    row[2] += says == "not_found"
    row[3] += bool(checked and not checked["ok"])
    log.append({**q, "says": says, "text": text, "good": good, "cited": [f"{s['doc']} {s['heading']}" for s in cited], "ok": checked and checked["ok"]})
    if not good:
        print("WRONG" if says == "answer" else "none ", q["kind"], q["q"], "→", q["answer"], q["doc"], q["clause"], "|", text.replace("\n", " ")[:160], "|", [f"{s['number']} {s['no']}" for s in sources][:5], flush=True)
print("kind        questions " + ("first  top3  top5" if what == "search" else "right  「見つかりません」  warned"))
for kind, r in [*score.items(), ("all", [sum(x) for x in zip(*score.values())])]:
    print(f"{kind:12}{r[0]:6}" + "".join(f"{x:8}" for x in r[1:]))
if len(sys.argv) > 3:
    Path(sys.argv[3]).write_text(json.dumps(log, ensure_ascii=False, indent=1), "utf-8")
core.close()
