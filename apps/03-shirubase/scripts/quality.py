"""How good is it really? Scores the answers and the contradictions with the models that are installed.

    python scripts/quality.py search  [own | A | B]                       which clause is found (needs only the search model)
    python scripts/quality.py answers [own | A | B]                       what is answered, and what is "Not found"
    python scripts/quality.py conflicts [samples | own1 | own2 | A | B]   contradictions between policies

"A" and "B" (questions in tests/questions.json, companies in tests/conflicts) were written by generative AI that had not seen the program, its
rules or its prompts. "own1", "own2" and the questions "own" were written by the generative AI that worked on the program, before the rules for
English existed. Everything but B was used to adjust the program; B was only used at the end, once.
Everything is calculated for one fixed day, 22 December 2026. A file name at the end keeps every single result.
"""
import json
import re
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

from ai_core import regulation
from ai_core.core import Core
from shirubase import conflicts
from shirubase.ask import Ask, day_of
from shirubase.checks import Checks
from shirubase.library import Library
from shirubase.search import Search

HERE = Path(__file__).resolve().parents[1]
TODAY = date(2026, 12, 22)
if len(sys.argv) < 2 or sys.argv[1] not in ("search", "answers", "conflicts"):
    sys.exit(__doc__)
what, part = sys.argv[1], (sys.argv[2:] or ["samples" if sys.argv[1] == "conflicts" else "own"])[0]


def says(text: str, wanted: str) -> bool:
    """One of the ways of writing it ("three|3") stands in the text. Numbers count as whole numbers: "£9" is not in "£95", "3" not in "3.1"."""
    plain = lambda s: re.sub(r"(?<=\d),(?=\d{3})", "", re.sub(r"\s+", " ", regulation.norm(s).casefold().replace("’", "'")))      # noqa: E731
    for way in map(plain, wanted.split("|")):
        left = r"(?<![\d.,£])" if way[0].isdigit() else "" if way[0] == "£" else r"\b"
        right = r"(?![\d%]|[.,:]\d)" if way[-1].isdigit() else r"\b" if len(way) <= 3 and way[-1].isalpha() else ""
        if re.search(left + re.escape(way) + right, plain(text)):
            return True
    return False


def keep(log: list) -> None:
    if len(sys.argv) > 3:
        Path(sys.argv[3]).write_text(json.dumps(log, ensure_ascii=False, indent=1), "utf-8")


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
    data = json.loads(gold.read_text("utf-8"))
    pairs_of = lambda x: {frozenset(((x["a"]["doc"], a), (x["b"]["doc"], b))) for a in x["a"]["clause"].split("|") for b in x["b"]["clause"].split("|")}        # noqa: E731
    right, near = {p: x["topic"] for x in data["conflicts"] for p in pairs_of(x)}, {p for x in data["near_misses"] for p in pairs_of(x)}
    key = lambda c: frozenset((c[s]["title"], c[s]["no"]) for s in "ab")            # noqa: E731
    real = {x["topic"] for x in data["conflicts"]}
    pairs = checks.pairs(checks._rows())
    chosen = {key(c) for c in pairs}
    print(f"{len(pairs)} pairs to read; {len({t for p, t in right.items() if p in chosen})} of {len(real)} real contradictions are among them, {len(near & chosen)} pairs that only look like one", flush=True)
    print("not among them:", sorted(real - {t for p, t in right.items() if p in chosen}))
    core.runtime.start(core.settings["fast_model"] or "qwen3.5-4b")
    log, begin = [], time.time()
    for c in pairs:
        r = conflicts.judge(core, c["a"], c["b"])
        log.append({"a": f"{c['a']['title']} {c['a']['heading']}", "b": f"{c['b']['title']} {c['b']['heading']}", "topic of gold": right.get(key(c), ""), "near": key(c) in near, "score": round(c["score"], 3), "tension": c["tension"],
                    "shown": "" if not (r["conflict"] and r["exact"]) else "contradiction" if r["seen"] and conflicts.sure(c["a"], c["b"], c["score"]) else "suspicion", **r})
    keep(log)
    for shown in (("contradiction",), ("contradiction", "suspicion")):
        rows = [x for x in log if x["shown"] in shown]
        print(f"{' + '.join(shown)}: {len({x['topic of gold'] for x in rows} - {''})} of {len(real)} real, {sum(not x['topic of gold'] for x in rows)} wrong")
    print(f"{(time.time() - begin) / max(1, len(pairs)):.0f} s for a pair")
    print("missed:", sorted(real - {x["topic of gold"] for x in log if x["shown"]}))
    for w in log:
        if w["shown"] and not w["topic of gold"]:
            print(f"wrong ({w['shown']}, {w['score']}):", w["a"], "×", w["b"], "|", w["a_quote"], "|", w["b_quote"], "|", w["why"])
    core.close()
    sys.exit()

questions = [q for q in json.loads((HERE / "tests/questions.json").read_text("utf-8")) if q["half"] == part]
ask = Ask(core, library, search, checks)
score: dict[str, list] = {}
log, begin = [], time.time()
if what == "answers":
    core.runtime.start(core.settings["fast_model"] or "qwen3.5-4b")
for q in questions:
    scope = next((d["scope"] for d in library.all() if q["doc"] and d["number"] == q["doc"]), None)
    dept = "Sales" if scope is None or "Sales" in scope else scope[0]         # asked by somebody who may read the answer
    places = {(q["doc"], q["clause"]), *(tuple(x.split("|")) for x in q["also"])}
    row = score.setdefault(q["kind"], [0, 0, 0, 0])
    row[0] += 1
    if what == "search":
        hits = search.run(q["q"], library.in_force(dept, day_of(q["q"], TODAY)[0]), 5)["hits"]
        ranks = [i for i, h in enumerate(hits) if (h["number"], h["no"]) in places and (not q["version"] or h["number"] != q["doc"] or f"(version {q['version']})" in h["doc"])]
        row[1] += bool(ranks and ranks[0] == 0)
        row[2] += bool(ranks and ranks[0] < 3)
        row[3] += bool(ranks)
        log.append({**q, "rank": ranks[0] + 1 if ranks else 0, "hits": [f"{h['doc']} {h['heading']}" for h in hits]})
        if not ranks and q["kind"] != "missing":
            print("not found:", q["q"], "→", q["doc"], q["clause"], "| first:", hits[0]["doc"] if hits else "-", hits[0]["heading"] if hits else "")
        continue
    events = list(ask.stream(q["q"], dept))
    text = "".join(e["text"] for e in events if e["type"] == "delta")
    kinds = {e["type"] for e in events}
    sources = next((e["sources"] for e in events if e["type"] == "sources"), [])
    checked = next((e for e in events if e["type"] == "checked"), None)
    said = "not_found" if "not_found" in kinds or "no_ai" in kinds else "answer"
    cited = [sources[n - 1] for n in checked["citations"] if n <= len(sources)] if checked else []
    ok = all(says(text, want) for want in q["answer"]) and any((s["number"], s["no"]) in places for s in cited)
    good = said == "not_found" if q["kind"] == "missing" else said == "answer" and ok
    row[1] += good
    row[2] += said == "not_found"
    row[3] += bool(checked and not checked["ok"])
    log.append({**q, "says": said, "text": text, "good": good, "cited": [f"{s['doc']} {s['heading']}" for s in cited], "sources": [f"{s['number']} {s['no']}" for s in sources], "ok": checked and checked["ok"], "dropped": any(e.get("dropped") for e in events)})
    if not good:
        print("WRONG" if said == "answer" else "none ", q["kind"], q["q"], "→", q["answer"], q["doc"], q["clause"], "|", text.replace("\n", " ")[:200], "|", log[-1]["sources"], flush=True)
print("kind        questions " + ("first  top3  top5" if what == "search" else "right  'Not found'  warned"))
for kind, r in [*score.items(), ("all", [sum(x) for x in zip(*score.values())])]:
    print(f"{kind:12}{r[0]:6}" + "".join(f"{x:8}" for x in r[1:]))
print(f"{(time.time() - begin) / max(1, len(questions)):.1f} s for a question")
keep(log)
core.close()
