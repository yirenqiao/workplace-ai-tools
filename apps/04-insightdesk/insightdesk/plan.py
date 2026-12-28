"""Question -> plan. The plan says what to calculate; it contains no numbers and no SQL.

Rules read what can be read with certainty: periods, "top 5", names of columns and names that stand in the data. English and Japanese (with Chinese)
have a rule set each, words_en.py and words_ja.py. The model is only asked what the remaining words mean, and may only choose from what the table
really has, or say that the table does not have it. Words that ended up nowhere are listed, so that a forgotten condition is visible before
anything is calculated.

plan = {set_id, metrics: [id], by: [{column, grain}], filters: [{column, op, value}], period: {start, end, words} | None,
        compare: "" | previous | prev_year, order: desc | asc | group | up | down, top: 0..100, chart: auto | bar | line | table}
"""
from __future__ import annotations

import json
from datetime import date
from types import ModuleType

from ai_core.errors import AIError
from ai_core.words_en import is_english

from . import roles, words_en, words_ja
from .reading import date_column
from .tables import USUAL, Tables, names

GRAINS = ("day", "week", "month", "quarter", "year")
OPS = ("is", "not", "contains", "gt", "gte", "lt", "lte")
LIMITS = OPS[3:]


def rules_for(question: str) -> ModuleType:
    return words_en if is_english(question) else words_ja


def choose_set(question: str, items: list[dict], tables: Tables) -> dict:
    return rank_sets(question, items, tables)[0][1]


def rank_sets(question: str, items: list[dict], tables: Tables) -> list[tuple[float, dict]]:
    """The tables, the one first that fits the question best."""
    return sorted(zip(rules_for(question).score(question, items, tables), items), key=lambda x: -x[0])


# ---------------------------------------------------------------- the model: what does an unknown word mean?
# The words are in the language of the question. {nothing} and {absent} are the two answers that point to no part of the table.
_TALK = {
    "en": {"nothing": "says nothing about the figures", "absent": "not in this table", "metric": "Figure: {name}", "by": "Split by: {column}", "filter": "Only: {column} is {value}",
           "user": "TABLE {table}\n\nCHOICES\n{choices}\n\nQUESTION {question}\nWORDS {words}",
           "system": ("You match words of a question to the parts of a table. Output JSON only. For each word:\n"
                      "1. \"is\": say in a few words what the word means in everyday British English, and what kind of shop, thing or cost it belongs to.\n"
                      "2. \"choice\": the one of the CHOICES that this fits best. People use nicknames, the trade of a customer, or an example of a kind of goods or costs.\n"
                      "   \"the vet\" is an animal doctor -> Only: Customer is Moorside Animal Clinic; \"jotters\" are small notebooks -> Only: Product is Notebooks A5 10 pack; \"train tickets\" are a cost of travelling -> Only: Expense type is Travel; "
                      "\"Scotland\" is where Edinburgh lies -> Only: Branch is Edinburgh\n"
                      "   A word that says how to divide the figures is \"Split by\": \"per outlet\" -> Split by: Store. \"Figure\" is only for words that name an amount or a number.\n"
                      "   \"{absent}\" is for everything that the table keeps no record of. That is often so: the temperature, a budget, a car park, parcels that were cancelled or damaged. A choice that only has something to do with it is not enough.\n"
                      "   \"{nothing}\" is for small talk and words of degree, such as \"urgently\" or \"roughly\".")},
    "ja": {"nothing": "関係しない言葉", "absent": "表にない", "metric": "数字：{name}", "by": "分け方：{column}", "filter": "条件：{column}が{value}",
           "user": "【表】{table}\n【選べるもの】\n{choices}\n\n【質問】{question}\n【意味を知りたい言葉】{words}",
           "system": ("質問の中の言葉が、表の中のどれのことかを当てる係です。【選べるもの】から1つずつ選び、JSONだけを出力します。\n"
                      "- 言い方が違っても、同じもの、その一部、その代表なら選ぶ。例：「電車賃」→ 費目が旅費交通費、「北海道」→ 支店が札幌支店、「飲み物」→ 商品分類が飲料。\n"
                      "- 地方や県の名前は、そこにある支店を選ぶ。例：「東北」「宮城」→ 支店が仙台支店。\n"
                      "- 何ごとに分けるかを言う言葉なら「分け方」を選ぶ。例：「売り場べつ」→ 分け方：店舗。\n"
                      "- 金額や数そのものを言う言葉だけ「数字」を選ぶ。\n"
                      "- 表に記録がないことは「{absent}」。例：「気温」「目標」「評判」。名前が似ているだけでは選ばない。\n"
                      "- 話しかけや程度を言う言葉は「{nothing}」。例：「急ぎ」「具合」。")}}


def _targets(item: dict, tables: Tables, words: list[str], have: dict, lang: str) -> dict[str, dict]:
    """label for the model -> what it stands for. Only things that exist, and only what the rules left open."""
    talk, near = _TALK[lang], rules_for(words[0]).resembles
    known = {f"{agg}:{c['name']}" for c in item["columns"] if roles.role(c["name"], c["kind"]) for agg in ("sum", "avg", "distinct")} | {"count"} if lang == "en" else set()
    # the English rules know every usual word for a figure; a model that may choose one takes "stock" for the units sold and "target" for the sales
    out: dict[str, dict] = {talk["metric"].format(name=name): {"metric": key} for key, name in names(item, lang).items() if key not in known and not (lang == "en" and key in USUAL)}
    texts = [c["name"] for c in item["columns"] if c["kind"] == "text"]
    if len(have["by"]) < 2:
        out |= {talk["by"].format(column=c): {"by": c} for c in texts if roles.role(c, "text") not in ("code", "remark")}
    for c in texts:
        if any(f["column"] == c for f in have["filters"]):
            continue
        values = tables.values(item, c)
        if len(values) <= 400:
            out |= {talk["filter"].format(column=c, value=v): {"filter": {"column": c, "op": "is", "value": [v]}} for v in list(dict.fromkeys([v for v in values if near(str(v), words)][:12] + values[:30]))}
    return out


def ask_model(gateway, question: str, words: list[str], item: dict, tables: Tables, have: dict) -> dict:
    """{"means": {word: target | "nothing" | "absent"}, "model"} or {"error"}. The model sees names of columns and
    frequent words in them, never a row and never a number."""
    lang = "en" if is_english(question) else "ja"
    talk, targets = _TALK[lang], _targets(item, tables, words, have, lang)
    choices = [*targets, talk["nothing"], talk["absent"]]
    one = {"type": "string", "enum": choices}
    if lang == "en":        # a small model finds "the chippy" among the customers when it has written down first what a chippy is
        one = {"type": "object", "additionalProperties": False, "required": ["is", "choice"], "properties": {"is": {"type": "string", "maxLength": 60}, "choice": one}}
    schema = {"type": "object", "additionalProperties": False, "required": words, "properties": {w: one for w in words}}
    user = talk["user"].format(table=item["name"], choices="\n".join(f"- {c}" for c in choices), question=question, words=("; " if lang == "en" else "、").join(words))
    system = talk["system"].replace("{nothing}", talk["nothing"]).replace("{absent}", talk["absent"])
    try:
        raw, info = gateway.text([{"role": "system", "content": system}, {"role": "user", "content": user}], "ask_data", floor=item["level"],
                                 local_only=True, max_tokens=40 + 60 * len(words), temperature=0, schema=schema)
        data = {w: v["choice"] if lang == "en" else v for w, v in json.loads(raw).items()}
        return {"means": {w: "nothing" if data[w] == talk["nothing"] else targets.get(data[w], "absent") for w in words}, "model": info.get("model", "")}
    except AIError as exc:
        return {"error": exc.as_dict()}
    except (ValueError, KeyError, TypeError):
        return {"error": {"code": "plan_unreadable", "params": {}}}


def use_word(plan: dict, target, assumed: bool) -> bool:
    """Puts the meaning of one word into the plan. Never overrides what stands in the question word for word."""
    if not isinstance(target, dict):
        return False
    if "metric" in target:
        if assumed:
            plan["metrics"] = [target["metric"]]
        elif target["metric"] not in plan["metrics"] and len(plan["metrics"]) < 2:
            plan["metrics"].append(target["metric"])
        return True
    if "by" in target:
        if all(b["column"] != target["by"] for b in plan["by"]) and len(plan["by"]) < 2:
            plan["by"].append({"column": target["by"], "grain": ""})
        return True
    f = target.get("filter")
    if f and all(e["column"] != f["column"] for e in plan["filters"]):
        plan["filters"].append(dict(f))
        return True
    return False


def make(gateway, question: str, tables: Tables, today: date, fiscal: int = 4, set_id: int | None = None, use_ai: bool = True) -> dict:
    """{plan, made_by: "ai" | "rules", model, notes: [{code, …}], meanings: [{word, target}]}

    The model is only asked about words that neither the rules nor the words the company has confirmed before cover,
    so most questions need no AI at all."""
    items, rules = tables.list(), rules_for(question)
    if not items:
        raise AIError("set_none")
    ranked = [(0.0, tables.get(set_id))] if set_id else rank_sets(question, items, tables)
    item, others = ranked[0][1], [i for score, i in ranked[1:3] if ranked[0][0] - score < 1]       # others: it could be this table as well
    reading = rules.read(question, item, tables, today, fiscal)
    plan, assumed, notes, made_by, model, meanings = reading.plan, reading.assumed, [], "rules", "", []
    words = tables.words(item["id"])
    for word in [w for w in reading.remaining(plan, [])[0] if w in words]:
        if use_word(plan, words[word], assumed):
            meanings.append({"word": word, "target": words[word], "by": "dictionary"})
            assumed = assumed and "metric" not in words[word]
    left, unknown = reading.remaining(plan, [m["word"] for m in meanings])
    if unknown and use_ai:
        unknown = unknown[:5]
        seen = ask_model(gateway, question, unknown, item, tables, plan)
        # nobody said which table, and this one does not know the word: ask about the next one
        for other in others if "error" not in seen and all(t == "absent" for t in seen["means"].values()) else []:
            second = rules.read(question, other, tables, today, fiscal)
            again = ask_model(gateway, question, unknown, other, tables, second.plan)
            if any(isinstance(t, dict) for t in again.get("means", {}).values()):
                item, reading, plan, seen, assumed = other, second, second.plan, again, second.assumed
                left = reading.remaining(plan, [])[0]
                break
        if "error" in seen:
            notes.append({"code": "no_ai", "error": seen["error"]})
        else:
            made_by, model = "ai", seen["model"]
            for word, target in seen["means"].items():
                if target == "absent":
                    notes.append({"code": "not_in_data", "word": word})
                elif target == "nothing" or not use_word(plan, target, assumed):
                    continue        # stays in the list of unused words, so that the person can judge it
                else:
                    meanings.append({"word": word, "target": target, "by": "ai"})
                    assumed = assumed and "metric" not in target
                left = [w for w in left if w != word]
            if meanings:        # 「中部エリア」: the other half of an expression that is understood now
                left = [w for w in reading.remaining(plan, [m["word"] for m in meanings])[0] if w in left]
    if assumed:
        notes.append({"code": "assumed_metric", "metric": plan["metrics"][0]})
    if left:
        notes.append({"code": "unused", "words": left[:6]})
    if date_column(item) and not plan["period"]:
        notes.append({"code": "no_period"})
    return {"plan": check(plan, item), "made_by": made_by, "model": model, "notes": notes, "meanings": meanings, "set": item["name"]}


def valid_target(target, item: dict) -> bool:
    """Only things that the table has can be learned."""
    texts = [c["name"] for c in item["columns"] if c["kind"] == "text"]
    if not isinstance(target, dict) or len(target) != 1:
        return False
    f = target.get("filter")
    return target.get("metric") in [m["id"] for m in item["metrics"]] or target.get("by") in texts or (
        isinstance(f, dict) and f.get("column") in texts and f.get("op") == "is" and isinstance(f.get("value"), list) and all(isinstance(v, str) for v in f["value"]))


def check(plan: dict, item: dict) -> dict:
    """Whatever comes from the screen, from a saved question or from the model: only existing things pass."""
    columns = {c["name"]: c["kind"] for c in item["columns"]}
    ids = [m["id"] for m in item["metrics"]]
    metrics = list(dict.fromkeys(m for m in plan.get("metrics") or [] if m in ids))[:3] or ids[:1]
    by = [{"column": b["column"], "grain": b.get("grain") or ""} for b in plan.get("by") or [] if columns.get(b.get("column")) in ("text", "date")]
    by = [{**b, "grain": (b["grain"] if b["grain"] in GRAINS else "month") if columns[b["column"]] == "date" else ""} for b in by][:2]
    filters = []
    for f in plan.get("filters") or []:
        kind, value = columns.get(f.get("column")), f.get("value")
        value = [v for v in (value if isinstance(value, list) else [value]) if isinstance(v, (str, int, float)) and not isinstance(v, bool)][:200]
        if kind in ("text", "number") and f.get("op") in OPS and value and (kind == "number") == (f["op"] in LIMITS or isinstance(value[0], (int, float))):
            filters.append({"column": f["column"], "op": f["op"], "value": value})
    period = plan.get("period")
    if period:
        try:
            start, end = date.fromisoformat(period["start"]), date.fromisoformat(period["end"])
            period = {"start": start.isoformat(), "end": end.isoformat(), "words": str(period.get("words") or "")[:40]} if start < end and date_column(item) else None
        except (KeyError, TypeError, ValueError) as exc:
            raise AIError("bad_input") from exc
    compare = plan.get("compare") if period and plan.get("compare") in ("previous", "prev_year") else ""
    order = plan.get("order") if plan.get("order") in ("desc", "asc", "group", *(("up", "down") if compare else ())) else "desc"
    top = plan.get("top") if isinstance(plan.get("top"), int) and 0 <= plan["top"] <= 100 else 0
    if any(b["grain"] for b in by):         # a line over time stands in the order of time; "our 4 best months" is a ranking
        order, top = (order, top) if top and order in ("desc", "asc") else ("group", 0)
    elif order == "group":
        order = "desc"
    return {"set_id": item["id"], "metrics": metrics, "by": by, "filters": filters, "period": period, "compare": compare, "order": order, "top": top,
            "chart": plan.get("chart") if plan.get("chart") in ("auto", "bar", "line", "table") else "auto"}
