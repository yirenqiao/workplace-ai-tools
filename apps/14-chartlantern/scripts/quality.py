"""Measures ChartLantern with data sets that were made by a generative AI that had not seen the program (tests/tables).

    python scripts/quality.py [en-a|en-b|en-c|a|b] [-v]

en-a, en-b, en-c: British tables; a, b: mostly Japanese ones. a is for tuning; b, and en-c after repairs, were measured once.
stories:    of the things that were planted in a table on purpose, how many does the article tell? (without AI, first reading of the columns)
sentences:  of the wrong numbers in sentences, how many are stopped, and how many right ones are stopped by mistake?
reasons:    of the sentences that claim to know why, how many are marked, and how many that only describe are marked by mistake? (en only)
"""
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from chartlantern import calc, read, write  # noqa: E402
from chartlantern.check import Checker  # noqa: E402
from chartlantern.words import words  # noqa: E402

FITS = {"overall_change": {"overall"}, "sudden_change": {"break", "spike"}, "one_off_spike": {"spike", "break"}, "overtake": {"overtake"}, "driver": {"driver", "share"}, "opposite": {"opposite"},
        "share_change": {"share", "driver"}, "gap": {"rank"}, "concentration": {"rank"}, "season": {"season"}, "measures_apart": {"apart"}, "relation": {"relation"}, "peak": {"peak", "valley"}}


def told(story: dict, q, chapters: list[dict]) -> bool:
    """The article has a chapter of a fitting kind about the same group, near the same period."""
    for c in chapters:
        if c["kind"] not in FITS[story["type"]]:
            continue
        text = " ".join([c["head"], *(s["text"] for s in c["steps"])])
        if any(name and name not in text for name in (story["subject"], story["other"] if story["type"] == "overtake" else None)):
            continue
        if story["type"] in ("sudden_change", "one_off_spike", "overtake", "peak") and story["period"] and q.grain not in ("", "name"):
            marks = [m[1] for s in c["steps"] for m in s["state"].get("marks", [])]
            near = 1 if story["type"] in ("sudden_change", "one_off_spike") else 3
            want = [i for i, t in enumerate(q.times) if t.startswith(story["period"]) or t == story["period"] or (story["period"].startswith("FY") and len(t) == 7 and f"FY{int(t[:4]) - (int(t[5:]) < 4)}" == story["period"])]
            if want and not any(want[0] - near <= k <= want[-1] + near for k in marks):
                continue
        return True
    return story["type"] == "opposite" and any(c["kind"] == "driver" and story["subject"] in c["steps"][-1]["text"] for c in chapters)


def main() -> None:
    which = next((a for a in sys.argv[1:] if not a.startswith("-")), "en-a")
    loud, folder = "-v" in sys.argv, HERE / "tests/tables" / which
    n = {k: 0 for k in ("must", "must_told", "may", "may_told", "wrong", "stopped", "right", "false_alarm", "own", "own_ok", "reason", "why", "why_seen", "plain", "plain_seen", "top", "right_open", "wrong_open")}
    for f in sorted(folder.glob("*.json")):
        truth = json.loads(f.read_text("utf-8"))
        w = words(truth["lang"])
        found = read.sheets(truth["file"], (folder / truth["file"]).read_bytes())
        table = read.clean(next((s for s in found if s["name"] == truth["sheet"]), found[0]))
        q = calc.Cube(table, calc.guess(table, w("calc.money"), truth["file"]), w("calc.count"), w("calc.count_unit"), w("calc.group"), w("calc.value"))
        article, judge = write.compose(q, w), Checker(q, w)
        for s in truth["stories"]:
            key = "must" if s["importance"] == 1 else "may"
            ok = told(s, q, [c for c in article["chapters"] if c["on"]])
            n[key] += 1
            n[key + "_told"] += ok
            if loud and not ok:
                print(f"{f.stem} not told ({s['importance']}): {s['type']} {s['subject'] or ''} {s['measure'] or ''} {s['period'] or ''}")
        for s in truth["sentences"]:
            got = judge.check(s["text"])["numbers"]
            tops = [g for g in got if g["status"] == "top"]
            n["top"] += len(tops)
            if loud and tops:
                print(f"{f.stem} superlative marked: {[(g['text'], g['whose']) for g in tops]} | {s['text']}")
            for want in s["numbers"]:
                place = s["text"].find(want["written"])
                hit = next((g for g in got if g["a"] <= place < g["b"] or place <= g["a"] < place + len(want["written"])), None)
                bad = hit is None or hit["status"] not in ("ok", "skip")
                open_ = hit is not None and hit["status"] == "unsure"
                n["right_open" if want["ok"] else "wrong_open"] += open_
                if want["ok"]:
                    n["right"] += 1
                    n["false_alarm"] += bad and not open_
                else:
                    n["wrong"] += 1
                    n["stopped"] += bad and hit is not None and not open_
                    n["reason"] += bad and hit is not None and hit["status"] == want["error"]
                if loud and (bad if want["ok"] else not bad or hit is None):
                    print(f"{f.stem} {'false alarm' if want['ok'] else 'missed ' + want['error']}: {want['written']} {hit and (hit['status'], hit.get('right'), hit.get('whose'))} | {s['text']}")
        for s in truth.get("reasons", []):
            seen, key = bool(judge.check(s["text"])["causes"]), "why" if s["reason"] else "plain"
            n[key] += 1
            n[key + "_seen"] += seen
            if loud and seen != s["reason"]:
                print(f"{f.stem} {'reason not seen' if s['reason'] else 'no reason, but marked'}: {s['text']}")
        for c in article["chapters"]:
            for text in [c["head"], *(s["text"] for s in c["steps"])]:
                got = judge.check(text, c["facts"], c["subject"], c["head"])
                if loud and got["causes"]:
                    print(f"{f.stem} own text marked as a cause: {[text[x['a']:x['b']] for x in got['causes']]} | {text}")
                for g in got["numbers"]:
                    n["own"] += 1
                    n["own_ok"] += g["status"] == "ok"
                    if loud and g["status"] != "ok":
                        print(f"{f.stem} own text: {g} | {text}")
    print(f"\nstories that must be told: {n['must_told']} of {n['must']}; stories that may be told: {n['may_told']} of {n['may']}")
    print(f"wrong numbers: {n['stopped']} of {n['wrong']} called wrong (with the right reason: {n['reason']}), {n['wrong_open']} \"could not be checked\", {n['wrong'] - n['stopped'] - n['wrong_open']} passed")
    print(f"right numbers: {n['right'] - n['false_alarm'] - n['right_open']} of {n['right']} passed, {n['right_open']} \"could not be checked\", {n['false_alarm']} called wrong by mistake")
    if n["why"]:
        print(f"claims of a cause marked: {n['why_seen']} of {n['why']}; sentences without one marked by mistake: {n['plain_seen']} of {n['plain']}")
    print(f"numbers in the article itself that found their calculation: {n['own_ok']} of {n['own']}")


if __name__ == "__main__":
    main()
