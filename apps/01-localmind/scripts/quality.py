"""Measures LocalMind with the material in tests/quality, which was written by somebody who had not seen the program. Everything is graded by code.

    python scripts/quality.py questions A [1-15]     asks the model the questions about the sample documents
    python scripts/quality.py search A               the same questions without a model: is the right document among the passages?
    python scripts/quality.py company A [model]      the night analysis of a small company; with "model" also the contradictions

Set A was used while the rules were written, set B only once at the end. Then the rule for tasks was extended, and set C (company C1 and C2) was run once. The model is the one of the settings, or MODEL=id.
"""
import json
import os
import re
import signal
import sys
import tempfile
import time
from datetime import date, datetime
from pathlib import Path

from ai_core import words_en
from ai_core.core import Core
from localmind import documents, rules
from localmind.ask import ask, before
from localmind.documents import Documents
from localmind.night import Night, candidate_pairs

MATERIAL = Path(__file__).resolve().parents[1] / "tests" / "quality"
TODAY = date(2026, 12, 22)          # the day on which the material says it is read
_NUMBER_WORDS = {*words_en.SMALL, *words_en.TENS}


def _plain(text: str) -> str:
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text.replace("\u2019", "'").replace("\u00a0", " ").replace("\u202f", " ").lower())
    return re.sub(r"\s+", " ", re.sub(r"\[\d+\]", "", text))


def says(text: str, wanted: str) -> bool:
    """One of the ways of writing it stands in the text, as a whole word or a whole number: "£9" is not in "£95", "14" not in "£1.14"."""
    text = _plain(text)
    for way in map(_plain, wanted.split("|")):
        way = way.strip()
        before = r"(?<![\d.])" if way[0].isdigit() else r"\b" if way[0].isalnum() else ""
        after = r"(?!\d|[.,]\d)" if way[-1].isdigit() else r"\b" if way.split()[-1] in _NUMBER_WORDS else ""          # "approve" may be "approved"
        if re.search(before + re.escape(way) + after, text):
            return True
    return False


def right(case: dict, text: str, last: str) -> bool:
    if case["kind"] == "missing":
        return last == "not_found"
    return last != "not_found" and all(says(text, n) for n in case["needs"]) and not any(says(text, n) for n in case["never"])


def _one(core: Core, docs: Documents, question: str, history: list[dict] = ()) -> tuple[str, dict]:
    text, seen = "", {}
    for event in ask(core, docs, question, history=list(history)):
        text += event["text"] if event["type"] == "delta" else ""
        seen[event["type"]] = event
        seen["last"] = event["type"]
    return text, seen


def questions(core: Core, name: str, part: str) -> None:
    docs, cases = Documents(), json.loads((MATERIAL / f"questions_{name}.json").read_text(encoding="utf-8"))
    first, last = map(int, part.split("-")) if part else (1, len(cases))
    core.runtime.start(os.environ.get("MODEL") or core.settings["fast_model"])
    good, seconds, passed_wrong, kinds = 0, 0.0, 0, {}
    for n, case in enumerate(cases[first - 1:last], first):
        history = []
        if case["before"]:
            history = [{"role": "user", "content": case["before"]}, {"role": "assistant", "content": re.sub(r"\[\d+\]", "", _one(core, docs, case["before"])[0])}]
        started = time.perf_counter()
        text, seen = _one(core, docs, case["q"], history)
        took, ok = time.perf_counter() - started, right(case, text, seen["last"])
        good, seconds, green = good + ok, seconds + took, seen.get("checked", {}).get("ok")
        passed_wrong += bool(not ok and green)
        k = kinds.setdefault(case["kind"], [0, 0])
        k[0], k[1] = k[0] + ok, k[1] + 1
        print(f"{n:2} {'OK ' if ok else 'NO '} {took:5.1f}s {case['kind']:9} {case['q']}  ->  {'NOT FOUND after reading ' + str(len(seen.get('sources', {}).get('sources', []))) if seen['last'] == 'not_found' else ' '.join(text.split())[:200]}{'' if ok else '   needs ' + str(case['needs'])}{'' if green is None else ' (checked: ok)' if green else ' (marked: ' + str(seen['checked']['unsupported'] + seen['checked']['unknown_numbers']) + ')'}", flush=True)
    print(f"{good} of {last - first + 1} right, {kinds}, {seconds / (last - first + 1):.1f} s each, wrong answers that the check let through: {passed_wrong}, {core.gateway._model_name('local')}")


def search(name: str) -> None:
    docs, cases, good, empty = Documents(), json.loads((MATERIAL / f"questions_{name}.json").read_text(encoding="utf-8")), 0, 0
    answered = [c for c in cases if c["kind"] != "missing"]
    for case in cases:
        history = [{"role": "user", "content": case["before"]}] if case["before"] else []
        found = [h["doc"] for h in docs.search(f"{before(case['q'], history)} {case['q']}")]
        ok = not found if case["kind"] == "missing" else case["doc"] in found
        good, empty = good + (ok and case["kind"] != "missing"), empty + (ok and case["kind"] == "missing")
        print(f"{'OK ' if ok else 'NO '} {case['kind']:9} {case['q']}  ->  {list(dict.fromkeys(found))}{'' if ok else '   wanted ' + repr(case['doc'])}")
    print(f"the right document is among the passages: {good} of {len(answered)}; nothing is shown when nobody wrote it: {empty} of {len(cases) - len(answered)}")


def company(core: Core, name: str, with_model: bool) -> None:
    folder = MATERIAL / f"company_{name}"
    gold = json.loads((folder / "gold.json").read_text(encoding="utf-8"))
    files = sorted(p for p in folder.iterdir() if p.suffix in (".md", ".csv"))
    documents.SAMPLES = folder          # these files instead of the samples
    docs = Documents(Path(tempfile.mkdtemp()) / "company.db")
    texts = {d["name"]: docs.get(d["id"], full=True)["text"] for d in docs.list()}
    assert len(texts) == len(files)

    due = [{"doc": n, **t} for n, text in texts.items() for t in rules.find_due(text, TODAY)]
    hits = []
    for want in gold["tasks"]:
        row = next((r for r in texts[want["doc"]].splitlines() if want["text"] in r), want["text"])
        same = lambda t: t["doc"] == want["doc"] and t not in hits and (want["text"] in t["line"] or t["line"] in row or all(c.strip() in row for c in t["line"].split(" · ")))  # noqa: E731,B023
        got = next((t for t in due if same(t) and t["due"] == want["due"]), None) or next((t for t in due if same(t)), None)
        if got:
            hits.append(got)
        ok = got and got["due"] == want["due"] and (got["state"] == "done") == want["done"]
        want["ok"] = bool(ok)
        if not ok:
            print(f"task: {want}  ->  {got}")
    extra = [t for t in due if t not in hits]
    for t in extra:
        print("no task:", t)
    print(f"tasks: {sum(w['ok'] for w in gold['tasks'])} of {len(gold['tasks'])} with the right date and state, {len(extra)} that are none")

    totals, seen = [{"doc": n, **t} for n, text in texts.items() for t in rules.check_totals(text)], []
    for want in gold["totals"]:
        got = next((t for t in totals if t not in seen and t["doc"] == want["doc"] and t["column"].strip("*") == want["column"].strip("*") and float(t["written"]) == float(want["written"])), None)
        if got:
            seen.append(got)
        want["found"] = bool(got and got["ok"] == want["ok"] and float(got["computed"]) == float(want["right"]))
        if not want["found"]:
            print(f"total: {want}  ->  {got}")
    alarms = [t for t in totals if t not in seen and not t["ok"]]
    for t in alarms:
        print("false alarm:", t)
    wrong = [w for w in gold["totals"] if not w["ok"]]
    print(f"totals: {sum(w['found'] for w in gold['totals'])} of {len(gold['totals'])} judged rightly, {sum(w['found'] for w in wrong)} of {len(wrong)} wrong ones found, {len(alarms)} false alarms")

    passages = docs.passages()

    def place(side: dict) -> tuple[str, str]:
        tight = lambda x: re.sub(r"[\s*_]+|^[-\d.]+ ", "", x)  # noqa: E731
        return side["doc"], next((p["heading"] for p in passages if p["doc"] == side["doc"] and tight(side["quote"])[:60] in tight(p["text"])), "?")
    wanted = {frozenset((place(c["a"]), place(c["b"]))): c["topic"] for c in gold["conflicts"]}
    tight = lambda x: re.sub(r"[\s*_\"']+", "", x).lower()  # noqa: E731

    def is_it(c: dict, want: dict) -> bool:
        """Both quotes are the sentences meant, or contain them, or are a good part of them."""
        sides = {x["doc"]: tight(x["quote"]) for x in (c["a"], c["b"])}
        return all(x["doc"] in sides and len(sides[x["doc"]]) > 20 and (tight(x["quote"])[:60] in sides[x["doc"]] or sides[x["doc"]] in tight(x["quote"])) for x in (want["a"], want["b"]))
    pairs = [frozenset((passages[i]["doc"], passages[i]["heading"]) for i in pair) for pair in candidate_pairs(passages)]
    print(f"contradictions among the {len(pairs)} pairs that are compared: {sum(w in pairs for w in wanted)} of {len(wanted)}; not compared: {[t for w, t in wanted.items() if w not in pairs]}")
    if not with_model:
        return
    core.settings.update({"fast_model": os.environ.get("MODEL") or core.settings["fast_model"], "deep_model": ""})
    night = Night(core, docs, docs.path, clock=lambda: datetime(2026, 12, 22, 22, 0))
    started = time.perf_counter()
    report = night.start()
    night.wait()
    r = night.report(report)
    hits = {c["topic"]: [x for x in r["conflicts"] if is_it(x, c)] for c in gold["conflicts"]}
    for x in r["conflicts"]:
        print("RIGHT " if any(x in h for h in hits.values()) else "NO    ", x["topic"], "|", x["a"]["quote"], "|", x["b"]["quote"], "|", x["why"])
    print(f"model: {sum(map(bool, hits.values()))} of {len(hits)} contradictions found, {sum(not any(x in h for h in hits.values()) for x in r['conflicts'])} reported that are none, {len(r['rejected'])} left out by the check, state {r['state']}, {time.perf_counter() - started:.0f} s, {r['model']}")


def main() -> None:
    what, name, *rest = [*sys.argv[1:], "", ""][:3]
    core = Core("localmind")
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(1))          # a time limit must not leave the model running
    try:
        if what == "questions":
            questions(core, name, rest[0])
        elif what == "search":
            search(name)
        elif what == "company":
            company(core, name, rest[0] == "model")
        else:
            print(__doc__)
    finally:
        core.close()


if __name__ == "__main__":
    main()
