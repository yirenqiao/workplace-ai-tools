"""Measures how well questions are read. The answers are graded by code.

    python scripts/quality.py                 130 questions, fixed rules only (a second)
    python scripts/quality.py model           the same with the installed model
    python scripts/quality.py words           words that no rule knows: this is what the model is there for

The questions were written by a generative AI that had not seen the rules. "round" 1 was used to improve the rules;
round 2 was measured once before anything was changed because of it (see the README).
The sample tables are created in a temporary folder, so that your own tables and words do not change the result.
"""
import json
import sys
import tempfile
import time
from datetime import date
from pathlib import Path

TODAY = date(2026, 12, 22)
UNITS = {"日": "day", "週": "week", "月": "month", "四半期": "quarter", "年": "year"}
GAP = ("unused", "not_in_data", "value_unknown")
# (question, table, word, what it stands for; None = the table has nothing about it). First list: used to write the instructions.
KNOWN = [("先月の運送代はいくら？", 2, "運送代", ["配送費"]), ("電気代を部門別に見たい", 2, "電気代", ["水道光熱費"]), ("今年度の給料の合計", 2, "給料", ["人件費"]), ("CMにかけたお金、去年と比べて", 2, "CM", ["広告宣伝費"]), ("オフィスの家賃は毎月いくら", 2, "家賃", ["家賃"]),
         ("洗い物用の商品、先月の売上", 1, "洗い物用", ["洗剤"]), ("衛生用品の売上を月別に", 1, "衛生用品", ["手袋・マスク"]), ("関西の先月の売上", 1, "関西", ["大阪支店"]), ("九州の売上の推移", 1, "九州", ["福岡支店"]), ("中部エリアの粗利", 1, "中部", ["名古屋支店"]), ("関東の先月の件数", 1, "関東", ["東京支店"]),
         ("トイレの紙は先月いくつ売れた", 1, "トイレ", ["トイレットペーパー 96巻"]), ("ワックスがけの商品の売上", 1, "ワックス", ["床用ワックス 18L"]), ("在庫が少ない商品は？", 1, "在庫", None), ("返品の多い商品トップ3", 1, "返品", None), ("天気がよかった日の売上", 1, "天気", None),
         ("予算の達成具合を支店別に", 1, "予算", None), ("店長が変わった月の売上", 1, "店長", None), ("クレームの件数を支店別に", 1, "クレーム", None), ("残業の多い部門は？", 2, "残業", None), ("従業員満足度の推移", 2, "満足度", None), ("競合と比べた売上", 1, "競合", None)]
UNSEEN = [("ガス代はいくらかかってる？", 2, "ガス", ["水道光熱費"]), ("宅配便代の推移", 2, "宅配便", ["配送費"]), ("残業代の合計を部門別に", 2, "残業代", ["人件費"]), ("チラシに使った金額、今年度", 2, "チラシ", ["広告宣伝費"]), ("事務所の賃料、去年はいくら", 2, "賃料", ["家賃"]), ("給与の月ごとの金額", 2, "給与", ["人件費"]),
          ("愛知の先月の売上", 1, "愛知", ["名古屋支店"]), ("首都圏の粗利率", 1, "首都圏", ["東京支店"]), ("掃除道具の売上を月別に", 1, "掃除道具", ["清掃用具"]), ("消毒液の先月の売上", 1, "消毒液", ["除菌スプレー 1L"]), ("使い捨て手袋の先月の数量", 1, "手袋", ["ニトリル手袋 100枚", "手袋・マスク"]),
          ("お弁当の容器は先月いくら売れた", 1, "弁当", ["フードパック 200個", "袋・容器"]), ("洗浄剤の売上、前年と比べて", 1, "洗浄剤", ["洗剤", "業務用洗剤 5L"]), ("値引きの多い担当者", 1, "値引", None), ("納期に遅れた件数", 1, "納期", None), ("来客数の推移", 1, "来", None), ("口コミの多い商品", 1, "口", None),
          ("離職の多い部門", 2, "離職", None), ("為替の影響を月別に", 1, "為替", None), ("入金が遅い顧客", 1, "入金", None), ("売上目標との差", 1, "目標", None), ("出張の回数を部門別に", 2, "出張", None)]


def judge(want: dict, made: dict) -> list[str]:
    """What is wrong with the plan; empty when it is right."""
    p, bad = made["plan"], []
    if want.get("impossible"):       # the missing thing has to be named
        said = " ".join(str(w) for n in made["notes"] if n["code"] in GAP for w in (n.get("words") or [n.get("word", "")]))
        thing = want["impossible"]
        return [] if any(thing[i:i + 2] in said for i in range(len(thing) - 1)) else ["not named: " + thing]
    if made["set"] != want["set"]:
        bad.append("table")
    if p["metrics"][0] not in want["metric"]:
        bad.append(f"figure {p['metrics'][0]}")
    if sorted(b["grain"] or b["column"] for b in p["by"]) != sorted(UNITS.get(b, b) for b in want.get("by", [])):
        bad.append(f"split {p['by']}")
    for op, key in (("is", "filters"), ("not", "not")):
        if {(f["column"], v) for f in p["filters"] if f["op"] in (op, "contains" if op == "is" else op) for v in f["value"]} != {(c, v) for c, values in want.get(key, {}).items() for v in values}:
            bad.append(f"{key} {p['filters']}")
    period = [p["period"]["start"], p["period"]["end"]] if p["period"] else None
    if period != want.get("period") and not (want.get("period") is None and p["compare"] and not p["period"]["words"]):
        bad.append(f"period {period}")
    if p["compare"] != want.get("compare", ""):
        bad.append(f"comparison {p['compare']}")
    if p["top"] != want.get("top", 0):
        bad.append(f"number {p['top']}")
    if want.get("order") and p["by"] and not any(b["grain"] for b in p["by"]) and {"up": "desc", "down": "asc"}.get(p["order"], p["order"]) != want["order"]:
        bad.append(f"order {p['order']}")
    return bad


def sample_tables():
    """The sample data as it is on 22 December 2026."""
    from insightdesk import samples
    from insightdesk.tables import Tables
    real = samples.tables
    samples.tables = lambda _today: real(TODAY)
    try:
        return Tables(Path(tempfile.mkdtemp()) / "insightdesk.db")
    finally:
        samples.tables = real


def main() -> None:
    from ai_core.core import Core
    from insightdesk import plan
    mode, tables, core = (sys.argv[1:] or ["rules"])[0], sample_tables(), None
    if mode != "rules":
        core = Core("insightdesk")
        core.runtime.start(core.settings["fast_model"])
    try:
        if mode == "words":
            for title, cases in (("used for the instructions", KNOWN), ("unseen", UNSEEN)):
                score = {True: [0, 0], False: [0, 0]}
                for question, table, word, right in cases:
                    made = plan.make(core.gateway, question, tables, TODAY, set_id=table)
                    values = [v for f in made["plan"]["filters"] for v in f["value"]]
                    good = any(v in values for v in right) if right else not any(word in m["word"] or m["word"] in word for m in made["meanings"])
                    score[right is not None][0] += good
                    score[right is not None][1] += 1
                    print("OK " if good else "NG ", question, " -> ", [(m["word"], m["target"]) for m in made["meanings"]] or made["notes"], flush=True)
                print(f"{title}: meaning {score[True][0]}/{score[True][1]}, not in the table {score[False][0]}/{score[False][1]}")
            return
        started, right = time.perf_counter(), {}
        cases = json.loads((Path(__file__).resolve().parents[1] / "tests" / "questions.json").read_text("utf-8"))
        for want in cases:
            made = plan.make(core.gateway if core else None, want["q"], tables, TODAY, use_ai=core is not None)
            bad = judge(want, made)
            right.setdefault(want["round"], []).append(not bad)
            if bad:
                print("NG ", want["q"], bad, "| warned" if any(n["code"] in (*GAP, "assumed_metric") for n in made["notes"]) else "", flush=True)
        for number, results in right.items():
            print(f"round {number}: {sum(results)}/{len(results)}")
        print(f"{(time.perf_counter() - started) / len(cases):.2f} s each")
    finally:
        if core:
            core.close()


if __name__ == "__main__":
    main()
