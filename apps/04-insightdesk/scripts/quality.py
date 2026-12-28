"""Measures how well questions are read. The answers are graded by code.

    python scripts/quality.py                 the English questions, fixed rules only (a few seconds)
    python scripts/quality.py model           the same with the installed model ("model A": only this set)
    python scripts/quality.py words           words that no rule knows: this is what the model is there for ("words unseen": only those that were not used for the instructions)
    python scripts/quality.py report          the monthly reports of the sample, with the text of the model, to be read by a person
    python scripts/quality.py japanese        the Japanese questions, on Japanese tables, fixed rules only

tests/questions.json has the sets "A" and "B" of a writer who saw neither the rules nor the code, and "own", written by the author before the rules. A and
own were used to improve the rules; B was measured once, after that (see the README).
The sample tables are created in a temporary folder, so that your own tables and words do not change the result.
"""
import json
import sys
import tempfile
import time
from datetime import date, timedelta
from pathlib import Path

TODAY = date(2026, 12, 22)
TESTS = Path(__file__).resolve().parents[1] / "tests"
GAP = ("unused", "not_in_data")
LIMITS = {"over": "gt", "at least": "gte", "under": "lt", "at most": "lte"}
# what a question calls a figure -> its id in the sample tables
FIGURES = {"sales": ["sum:Net amount"], "units": ["sum:Qty"], "cost": ["sum:Cost"], "gross profit": ["own:gross_profit"], "gross margin": ["own:gross_margin"], "average price": ["own:average_price", "avg:Unit price"],
           "average order value": ["own:order_value", "avg:Net amount"], "average units": ["avg:Qty"], "sales per customer": ["own:sales_per_customer"], "number of orders": ["distinct:Order no.", "count"], "number of customers": ["distinct:Customer"],
           "number of products": ["distinct:Product"], "number of sales people": ["distinct:Sales person"], "number of branches": ["distinct:Branch"], "overheads": ["sum:Amount"]}
# (question, table, word, what it stands for; None = the table has nothing about it). First list: used to write the instructions for the model.
KNOWN = [("What did couriers cost us last month?", 2, "couriers", ["Delivery"]), ("electricity by branch", 2, "electricity", ["Utilities"]), ("wages this financial year", 2, "wages", ["Staff costs"]), ("How much went on advertising compared with last year?", 2, "advertising", ["Marketing"]), ("What does the lease cost us each month?", 2, "lease", ["Rent"]),
         ("detergent sales last month", 1, "detergent", ["Cleaning", "Washing-up liquid 20 L"]), ("loo roll by month", 1, "loo", ["Toilet rolls 48 pack"]), ("binders sold in October", 1, "binders", ["Lever arch files 10 pack"]), ("How much did the gym buy this year?", 1, "gym", ["Dunmere Leisure Centre"]), ("sales to the dentist in November", 1, "dentist", ["Larkholm Dental Practice"]),
         ("sales to the chippy", 1, "chippy", ["Tidewell Fish Bar"]), ("mug sales by quarter", 1, "mug", ["Hot cups 12 oz 1,000 pack"]), ("the hotel in Wexcliffe that sits on the seafront, sales this year", 1, "seafront", ["Wexcliffe Harbour Hotel"]),
         ("Which products are nearly out of stock?", 1, "stock", None), ("Most returned products", 1, "returned", None), ("Sales on rainy days", 1, "rainy", None), ("Budget against actual by branch", 1, "budget", None), ("Sales in the month the manager changed", 1, "manager", None), ("Complaints per branch", 1, "complaints", None),
         ("Which branch does the most overtime?", 2, "overtime", None), ("How happy are our staff?", 2, "happy", None), ("Sales compared with our competitors", 1, "competitors", None)]
UNSEEN = [("gas bill per branch", 2, "gas", ["Utilities"]), ("postage over the last six months", 2, "postage", ["Delivery"]), ("How much do salaries come to?", 2, "salaries", ["Staff costs"]), ("What did the leaflets cost this financial year?", 2, "leaflets", ["Marketing"]), ("premises by branch, last year", 2, "premises", ["Rent"]), ("pension contributions by month", 2, "pension", ["Staff costs"]),
          ("folders last month", 1, "folders", ["Lever arch files 10 pack"]), ("How much did the lawyers buy this year?", 1, "lawyers", ["Vennholt Solicitors"]), ("sales to the doctors", 1, "doctors", ["Thornquay Surgery"]), ("tissue sales by month", 1, "tissue", ["Toilet rolls 48 pack", "Paper towels 3,000 sheets", "Washroom"]), ("PPE sales by month", 1, "ppe", ["Gloves & aprons", "Nitrile gloves 1,000 box", "Disposable aprons 500 roll"]),
          ("What does the playgroup spend with us?", 1, "playgroup", ["Brindlemere Nursery"]), ("lunch containers sold in October", 1, "containers", ["Takeaway boxes 300 pack", "Catering disposables"]),
          ("discounts by rep", 1, "discounts", None), ("late deliveries by branch", 1, "late", None), ("footfall by branch", 1, "footfall", None), ("Which products get the best reviews?", 1, "reviews", None), ("resignations by branch", 2, "resignations", None), ("effect of the exchange rate by month", 1, "exchange", None),
          ("Which customers are slow to settle?", 1, "settle", None), ("difference from the sales target", 1, "target", None), ("business trips per branch", 2, "trips", None)]


def judge(want: dict, made: dict) -> list[str]:
    """What is wrong with the plan; empty when it is right, or as good as one of the other answers that the writer allows."""
    first = _judge(want, made)
    return [] if any(not _judge({**{k: v for k, v in want.items() if k != "or"}, **other}, made) for other in want.get("or", [])) else first


def _judge(want: dict, made: dict) -> list[str]:
    p, bad = made["plan"], []
    if want.get("missing"):       # the missing thing has to be named
        said = " ".join(str(w) for n in made["notes"] if n["code"] in GAP for w in (n.get("words") or [n.get("word", "")])).lower()
        thing = want["missing"].lower()
        return [] if (any(w[:6] in said for w in thing.split() if len(w) > 2) if thing.isascii() else any(thing[i:i + 2] in said for i in range(len(thing) - 1))) else ["not named: " + thing]
    if made["set"] != want["table"]:
        bad.append("table")
    if p["metrics"][0] not in [i for m in want["metric"] for i in FIGURES.get(m, [m])]:
        bad.append(f"figure {p['metrics'][0]}")
    if sorted(b["grain"] or b["column"] for b in p["by"]) != sorted(want.get("by", [])):
        bad.append(f"split {[b['grain'] or b['column'] for b in p['by']]}")
    for op, key in (("is", "only"), ("not", "except")):
        if {(f["column"], v) for f in p["filters"] if f["op"] in (op, "contains" if op == "is" else op) for v in f["value"]} != {(c, v) for c, values in want.get(key, {}).items() for v in values}:
            bad.append(f"{key} {[f['value'] for f in p['filters'] if f['op'] == op]}")
    limits = {(f["column"], f["op"], f["value"][0]) for f in p["filters"] if f["op"] in LIMITS.values()}
    if limits != {(c, LIMITS[op], n) for c, op, n in want.get("limits", [])}:
        bad.append(f"limits {limits}")
    period, right = p["period"], want.get("period")
    if (right is None) != (period is None) and not (right is None and p["compare"] and not period["words"]) or right and period and [period["start"], _last(period["end"], 1)] != [right[0], _last(right[1])]:
        bad.append(f"period {period and [period['start'], period['end']]}")
    if p["compare"] != {"last year": "prev_year"}.get(want.get("compare", ""), want.get("compare", "")):
        bad.append(f"comparison {p['compare']}")
    if p["top"] != want.get("top", 0):
        bad.append(f"number {p['top']}")
    if want.get("order") and p["by"] and not any(b["grain"] for b in p["by"]) and {"up": "desc", "down": "asc"}.get(p["order"], p["order"]) != {"largest": "desc", "up": "desc", "smallest": "asc", "down": "asc"}[want["order"]]:
        bad.append(f"order {p['order']}")
    return bad


def _last(end: str, shift: int = 0) -> str:
    """The last day of a period; one that is not over yet ends today."""
    return min(date.fromisoformat(end) - timedelta(days=shift), TODAY).isoformat()


def sample_tables(maker=None):
    """The sample data as it is on 22 December 2026, or other tables."""
    from insightdesk import samples
    from insightdesk.tables import Tables
    real = samples.tables
    samples.tables = lambda _today: (maker or real)(TODAY)
    try:
        return Tables(Path(tempfile.mkdtemp()) / "insightdesk.db")
    finally:
        samples.tables = real


def reports(core, tables) -> None:
    from insightdesk.report import Reports
    from insightdesk.tables import LOCALES
    maker = Reports(core, tables, LOCALES)
    for table, month, lang in ((1, "2026-11", "en"), (2, "2026-11", "en"), (1, "2026-10", "en"), (1, "2026-07", "en"), (2, "2026-07", "en"), (1, "2026-11", "ja"), (1, "2026-11", "zh")):
        started = time.perf_counter()
        made = maker.create(table, month, lang, TODAY, 4)
        figures = time.perf_counter()
        d = maker.write(made["id"])["data"]
        print(f"\n=== {d['set']} {month} {lang}: figures {figures - started:.1f} s, text {time.perf_counter() - figures:.1f} s {d['note']}")
        print("\n".join([*(f"fact [{i}] {x}" for i, x in enumerate(d["facts"], 1)), *(f"  + {x['text']} {x['facts']}" for x in d["summary"]), *(f"  ? {x['text']} | {x['check']}" for x in d["guesses"]), *(f"  - {x['text']} ({x['why']} {x['numbers']})" for x in d["dropped"])]), flush=True)


def main() -> None:
    from ai_core.core import Core
    from insightdesk import plan
    mode, only = (sys.argv[1:] or ["rules"])[0], sys.argv[2:]
    maker, name = None, "questions.json"
    if mode == "japanese":
        sys.path.insert(0, str(TESTS))
        from japanese_tables import tables as maker
        name = "japanese_questions.json"
    tables, core = sample_tables(maker), None
    if mode in ("model", "words", "report"):
        core = Core("insightdesk")
        core.runtime.start(core.settings["fast_model"] or "qwen3.5-4b")
        while not core.gateway.local_ready():
            time.sleep(.3)
    try:
        if mode == "words":
            for title, cases in (("known", KNOWN), ("unseen", UNSEEN)):
                if only and title not in only:
                    continue
                score, started = {True: [0, 0], False: [0, 0]}, time.perf_counter()
                for question, table, word, right in cases:
                    made = plan.make(core.gateway, question, tables, TODAY, set_id=table)
                    values = [v for f in made["plan"]["filters"] for v in f["value"]]
                    good = any(v in values for v in right) if right else not any(word in m["word"] or m["word"] in word for m in made["meanings"])
                    score[right is not None][0] += good
                    score[right is not None][1] += 1
                    print("OK " if good else "NG ", question, " -> ", [(m["word"], m["target"]) for m in made["meanings"]] or made["notes"], flush=True)
                print(f"{title}: meaning {score[True][0]}/{score[True][1]}, not in the table {score[False][0]}/{score[False][1]}, {(time.perf_counter() - started) / len(cases):.1f} s each", flush=True)
            return
        if mode == "report":
            return reports(core, tables)
        started, right, warned, false, asked = time.perf_counter(), {}, 0, [], 0
        cases = [c for c in json.loads((TESTS / name).read_text("utf-8")) if not only or c["set"] in only]
        for want in cases:
            made = plan.make(core.gateway if core else None, want["q"], tables, TODAY, use_ai=core is not None)
            bad = judge(want, made)
            asked += made["made_by"] == "ai"
            if made["made_by"] == "ai":
                print("model:", want["q"], [(m["word"], m["target"]) for m in made["meanings"]], [n for n in made["notes"] if n["code"] in GAP], flush=True)
            unused = [w for n in made["notes"] if n["code"] in GAP for w in (n.get("words") or [n["word"]])]
            right.setdefault(want["set"], []).append(not bad)
            if bad:
                warned += bool(unused) or any(n["code"] == "assumed_metric" for n in made["notes"])
                print("NG ", want["q"], bad, "| warned" if unused else "", unused or "", flush=True)
            elif unused and not want.get("missing"):
                false.append((want["q"], unused))
        for q, words in false:
            print("needless warning", q, words)
        for number, results in right.items():
            print(f"set {number}: {sum(results)}/{len(results)}")
        print(f"{warned} of the {sum(not x for r in right.values() for x in r)} wrong ones came with a warning, {len(false)} right ones as well; {(time.perf_counter() - started) / len(cases):.2f} s each, the model was asked for {asked}")
    finally:
        if core:
            core.close()


if __name__ == "__main__":
    main()
