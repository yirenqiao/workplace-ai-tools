"""The monthly report. Everything that is a number is calculated here; the model only turns finished facts into sentences.

Two kinds of text are kept apart: sentences that name the facts they rest on, and guesses about reasons, which no table
can prove. What the data itself makes doubtful (rows entered twice, a digit too many, a month that is not over) is
found by rules and comes with its effect on the total.
"""
from __future__ import annotations

import json
import re
import threading
from collections import defaultdict
from datetime import date, timedelta
from statistics import median

from ai_core import i18n, periods, verify
from ai_core.core import Core
from ai_core.errors import AIError

from . import calculate, roles, values
from .plan import check as check_plan
from .reading import date_column
from .tables import Tables, inside, names, now, q

FEATURE = "monthly"


def rate(now_value, before) -> float | None:
    return (now_value - before) / abs(before) if now_value is not None and before else None


def dimensions(item: dict, tables: Tables) -> list[str]:
    """Text columns that are worth a breakdown: more than one value, but not one per row."""
    out = []
    for c in item["columns"]:
        if c["kind"] == "text" and roles.role(c["name"], "text") not in ("code", "remark"):
            n = len(tables.values(item, c["name"]))
            if 2 <= n <= max(60, item["rows"] * .05) and n <= 300:
                out.append((c["name"], n))
    return [name for name, _ in sorted(out, key=lambda x: x[1])][:5]


def build(item: dict, month: str, tables: Tables, names_: dict[str, str], today: date, fiscal: int = 4) -> dict:
    """All figures of one month, each calculated twice (SQL and Python)."""
    dates = date_column(item)
    if not dates:
        raise AIError("report_no_date")
    start = date.fromisoformat(month + "-01")
    end, full = periods.add_months(start, 1), periods.add_months(start, 1)
    first, last = tables.run(f"SELECT MIN({q(dates)}), MAX({q(dates)}) FROM {q(item['name'])}")[1][0]
    if not first or last < start.isoformat() or first >= end.isoformat():
        raise AIError("report_no_rows", month=month)
    if end > today + timedelta(days=1):       # not over yet: everything is compared with the same days of the other months
        end = min(date.fromisoformat(last), today) + timedelta(days=1)
    period = {"start": start.isoformat(), "end": end.isoformat(), "words": ""}
    main, found, currency = item["metrics"][0], roles.of(item["columns"], item["name"]), item["info"]["currency"]
    checked = {"groups": 0, "ok": True}

    def ask(metrics: list[str], by: list[dict], span: dict, compare: str = "", filters: list | None = None) -> dict:
        plan = check_plan({"metrics": metrics, "by": by, "filters": filters or [], "period": span, "compare": compare, "order": "desc", "top": 0}, item)
        result = calculate.run(plan, item, tables, names_, fiscal)
        checked["groups"] += result["check"]["groups"]
        checked["ok"] = checked["ok"] and result["check"]["ok"] is not False
        return result

    wanted = [main["id"], *(i for i in ("own:gross_profit", f"sum:{found.get('profit')}", "own:gross_margin", f"distinct:{found['order']}" if "order" in found else "count" if "sales" in found else "", "own:sales_per_customer") if i != main["id"] and any(m["id"] == i for m in item["metrics"]))]
    kpis = []
    for metric in wanted:
        m = next(x for x in item["metrics"] if x["id"] == metric)
        prev, year = ask([metric], [], period, "previous"), ask([metric], [], period, "prev_year")
        before_exists, year_exists = first < period["start"], first <= periods.shifted(period, "prev_year")["start"]
        kpis.append({"id": metric, "name": names_[metric], "format": m["format"], "currency": currency, "value": prev["total"][0], "previous": prev["total_before"][0] if before_exists and prev["total_before"] else None,
                     "prev_year": year["total_before"][0] if year_exists and year["total_before"] else None})
    span = {"start": max(periods.add_months(start, -12).isoformat(), first[:7] + "-01"), "end": period["end"], "words": ""}
    trend = [{"month": r["key"][0], "value": r["values"][0]} for r in ask([main["id"]], [{"column": dates, "grain": "month"}], span)["rows"]]
    year_start = date(periods.fiscal_year(start, fiscal), fiscal, 1)
    to_date = {"start": year_start.isoformat(), "end": period["end"], "words": ""}
    sofar = ask([main["id"]], [], to_date, "prev_year")
    year_to_date = {"start": to_date["start"], "value": sofar["total"][0], "prev_year": sofar["total_before"][0] if first <= periods.shifted(to_date, "prev_year")["start"] and sofar["total_before"] else None}

    breakdowns = []
    for column in dimensions(item, tables):
        rows = ask([main["id"]], [{"column": column, "grain": ""}], period, "previous")["rows"]
        breakdowns.append({"column": column, "rows": [{"key": r["key"][0], "value": r["values"][0] or 0, "previous": (r["before"] or [0])[0] or 0, "share": r["share"]} for r in rows]})
    total, before = kpis[0]["value"] or 0, kpis[0]["previous"]
    drivers = _drivers(item, tables, ask, main["id"], period, breakdowns, total - before) if before is not None else []
    return {"set": item["name"], "month": month, "until": (end - timedelta(days=1)).day if end != full else 0, "period": period, "main": {"id": main["id"], "name": names_[main["id"]], "format": main["format"], "currency": currency}, "kpis": kpis, "trend": trend, "year_to_date": year_to_date,
            "breakdowns": breakdowns, "drivers": drivers, "movers": _movers(item, tables, dates, main, breakdowns, start, end == full), "doubts": _doubts(item, tables, dates, main, period, last, today),
            "check": checked}


def _drivers(item, tables, ask, metric: str, period: dict, breakdowns: list[dict], change: float) -> list[dict]:
    """Which part explains most of the change, first by one column, then by a second one inside it."""
    if not change:
        return []
    found = []
    for b in breakdowns:
        if len(b["rows"]) < 2:
            continue
        top = max(b["rows"], key=lambda r: (r["value"] - r["previous"]) * (1 if change > 0 else -1))
        moved = top["value"] - top["previous"]
        if moved * change > 0:
            found.append({"path": [{"column": b["column"], "value": top["key"]}], "change": moved, "share": moved / change, "size": len(b["rows"])})
    # a column with few values explains a lot by itself, so the comparison takes the number of values into account
    found.sort(key=lambda d: -(d["share"] - 1 / d["size"]))
    if found:
        lead = found[0]["path"][0]
        inner = []
        for b in breakdowns:
            if b["column"] == lead["column"] or lead["value"] is None:
                continue
            rows = ask([metric], [{"column": b["column"], "grain": ""}], period, "previous", [{"column": lead["column"], "op": "is", "value": [lead["value"]]}])["rows"]
            if len(rows) < 2:
                continue
            top = max(rows, key=lambda r: ((r["values"][0] or 0) - ((r["before"] or [0])[0] or 0)) * (1 if change > 0 else -1))
            moved = (top["values"][0] or 0) - ((top["before"] or [0])[0] or 0)
            if moved * change > 0:
                inner.append({"path": [lead, {"column": b["column"], "value": top["key"][0]}], "change": moved, "share": moved / change, "size": len(rows)})
        found += sorted(inner, key=lambda d: -d["share"])[:2]
    return found[:5]


def _movers(item, tables, dates: str, main: dict, breakdowns: list[dict], start: date, over: bool) -> list[dict]:
    """Names that were there in each of the last three months and are gone now, and names that are new."""
    out, column = [], main["a"]["column"]
    since = periods.add_months(start, -3).isoformat()
    for b in breakdowns:
        if len(b["rows"]) < 5:
            continue
        _, rows = tables.run(f"SELECT {q(b['column'])}, substr({q(dates)}, 1, 7), SUM({q(column)}) FROM {q(item['name'])} WHERE {q(dates)} >= '{since}' AND {q(dates)} < '{periods.add_months(start, 1).isoformat()}' "
                             f"AND {q(b['column'])} IS NOT NULL GROUP BY 1, 2", 100_000)
        seen: dict[str, dict[str, float]] = defaultdict(dict)
        for name, month, value in rows:
            seen[name][month] = value or 0
        this, earlier = start.isoformat()[:7], [periods.add_months(start, -i).isoformat()[:7] for i in (1, 2, 3)]
        for name, months in seen.items():
            if over and this not in months and all(m in months for m in earlier):
                out.append({"kind": "gone", "column": b["column"], "name": name, "value": sum(months[m] for m in earlier) / 3})
            elif this in months and not any(m in months for m in earlier):
                old = tables.run(f"SELECT 1 FROM {q(item['name'])} WHERE {q(b['column'])} = '{name.replace(chr(39), chr(39) * 2)}' AND {q(dates)} < '{since}' LIMIT 1")[1]
                if not old:
                    out.append({"kind": "new", "column": b["column"], "name": name, "value": months[this]})
    return sorted(out, key=lambda m: -abs(m["value"]))[:6]


def _doubts(item, tables, dates: str, main: dict, period: dict, last: str, today: date) -> list[dict]:
    """What a careful person would look at before handing the report in."""
    out, column = [], main["a"]["column"]
    span = f"{q(dates)} >= '{period['start']}' AND {q(dates)} < '{period['end']}'"
    final = periods.add_months(date.fromisoformat(period["start"]), 1) - timedelta(days=1)
    if final.isoformat() >= period["end"]:
        out.append({"code": "not_over", "date": (date.fromisoformat(period["end"]) - timedelta(days=1)).isoformat(), "effect": None})
    elif last < (final - timedelta(days=4)).isoformat():
        out.append({"code": "ends_early", "date": last, "effect": None})
    columns = [c["name"] for c in item["columns"]]
    _, rows = tables.run(f"SELECT {', '.join(map(q, columns))} FROM {q(item['name'])} WHERE {span}", 300_000)
    money_at = columns.index(column) if column in columns else None
    seen: dict[tuple, int] = defaultdict(int)
    for r in rows:
        seen[r] += 1
    twice = [(r, n - 1) for r, n in seen.items() if n > 1]
    if twice:
        effect = sum((r[money_at] or 0) * n for r, n in twice) if money_at is not None else None
        out.append({"code": "twice", "count": sum(n for _, n in twice), "effect": effect, "rows": [_brief(r, columns) for r, _ in twice[:3]]})
    # one digit too many: compared with what is usual for the same product (or the same kind of cost)
    found = roles.of(item["columns"], item["name"])
    group = found.get("product") or found.get("expense")
    for number in [c["name"] for c in item["columns"] if c["kind"] == "number"]:
        if number not in (column, found.get("units")):
            continue
        i, g = columns.index(number), columns.index(group) if group else None
        _, history = tables.run(f"SELECT {q(group) if group else 0}, {q(number)} FROM {q(item['name'])} WHERE {q(number)} IS NOT NULL", 300_000)
        usual: dict = defaultdict(list)
        for key, value in history:
            usual[key].append(value)
        middle = {k: (median(v), sorted(v)[int(len(v) * .99)] if len(v) >= 100 else None, len(v)) for k, v in usual.items()}
        for r in rows:
            m, high, n = middle.get(r[g] if g is not None else 0, (0, None, 0))
            if r[i] is not None and n >= 20 and m > 0 and r[i] >= m * 8 and (high is None or r[i] > high * 2.5):
                if not any(d["code"] == "unusual" and d["rows"][0] == _brief(r, columns) for d in out):
                    out.append({"code": "unusual", "column": number, "value": r[i], "usual": m, "times": round(r[i] / m, 1), "group": r[g] if g is not None else None,
                                "effect": (r[money_at] or 0) if money_at is not None else None, "rows": [_brief(r, columns)]})
    for c in item["columns"]:
        i = columns.index(c["name"])
        blank = [r for r in rows if r[i] is None]
        if blank and roles.role(c["name"], c["kind"]) != "remark":
            out.append({"code": "blank", "column": c["name"], "count": len(blank), "effect": sum(r[money_at] or 0 for r in blank) if money_at is not None else None})
    return out[:8]


def _brief(row: tuple, columns: list[str]) -> str:
    return " · ".join(f"{v:,.2f}" if isinstance(v, (int, float)) and roles.is_money(c) else str(v) for v, c in zip(row, columns) if v is not None)[:160]


# ---------------------------------------------------------------- facts in words, and the text of the model
def facts(data: dict, lang: str, locales) -> list[tuple[str, str]]:
    """(kind, sentence), made by code. The model may use nothing else."""
    texts = i18n.bundle(lang, locales)

    def say(key: str, **params) -> str:
        text = texts[f"fact.{key}"]
        for k, v in params.items():
            text = text.replace("{" + k + "}", str(v))
        return text

    def change(now_value, before) -> str:
        r = rate(now_value, before)
        return "–" if r is None else say("same") if not round(r, 3) else say("up" if r >= 0 else "down", rate=f"{abs(r) * 100:.1f}%")
    form, out = data["main"]["format"], []

    def money(value, form: str) -> str:
        return values.said(value, form, data["main"]["currency"], texts["fact.yen"])
    y, m = data["month"].split("-")
    m = texts[f"month.{int(m)}"]
    for i, k in enumerate(data["kpis"]):
        text = say("value", month=say("month_until" if data["until"] else "month", y=y, m=m, d=data["until"]), name=k["name"], value=money(k["value"], k["format"]))
        if k["format"] == "percent":
            parts = [say("before_rate", what=say(w), before=money(k[f], "percent"), diff=f"{abs((k['value'] or 0) - k[f]) * 100:.1f}", way=say("higher" if (k["value"] or 0) >= k[f] else "lower")) for w, f in (("previous", "previous"), ("prev_year", "prev_year")) if k[f] is not None and k["value"] is not None]
        else:
            parts = [say("before", what=say(w), before=money(k[f], k["format"]), change=change(k["value"], k[f])) for w, f in (("previous", "previous"), ("prev_year", "prev_year")) if k[f]]
        out.append(("total" if not i else "figure", text + "".join(parts)))
    ytd = data["year_to_date"]
    if ytd["value"] is not None and ytd["start"] != data["period"]["start"]:
        out.append(("ytd", say("ytd", name=data["main"]["name"], value=money(ytd["value"], form)) + (say("before", what=say("prev_year_span"), before=money(ytd["prev_year"], form), change=change(ytd["value"], ytd["prev_year"])) if ytd["prev_year"] else "")))
    total = data["kpis"][0]
    for d in data["drivers"][:4]:
        where = say("inside").join(say("named", column=inside(p["column"], lang) if i else p["column"], name=p["value"] if p["value"] is not None else say("blank")) for i, p in enumerate(d["path"]))
        key = ("driver_up" if d["change"] > 0 else "driver_down") + ("_more" if d["share"] > 1 else "")
        out.append(("driver", say(key, where=where, change=money(abs(d["change"]), form), share=f"{d['share'] * 100:.0f}%", all=money(abs((total["value"] or 0) - (total["previous"] or 0)), form))))
    for v in data["movers"][:3]:
        out.append((v["kind"], say(v["kind"], column=v["column"], name=v["name"], value=money(v["value"], form))))
    for b in data["breakdowns"][:3]:
        rows = [r for r in b["rows"] if r["value"]]
        if rows:
            best = max(rows, key=lambda r: r["value"])
            out.append(("best", say("best", column=inside(b["column"], lang), name=best["key"] if best["key"] is not None else say("blank"), value=money(best["value"], form), share=f"{(best['share'] or 0) * 100:.0f}%")))
    return list(dict.fromkeys(out))


# one instruction per language: small models answer in the language of the instruction, whatever it asks for
_SYSTEM = {
    "ja": ("あなたは日本企業の営業企画の担当者です。上司に出す月報の文章を、【事実】だけを使って日本語（です・ます）で書き、JSONだけを出力します。\n"
           "1. summary：大事な順に3～4文。1文に1つのことを書く。最初の文は全体の結果。どこが増減を動かしたかを必ず入れる。\n"
           "2. 数字は【事実】のとおりに書き写す。計算しない。丸めない。facts には使った事実の番号を入れる。\n"
           "3. guesses：増減が起きた理由の推測を1～3個。text には理由そのものを書き、数字は書かない。check には、それを確かめる方法を、1つずつ違う内容で書く。例：「大口の顧客が、ほかの会社に切り替えた可能性があります」→「担当者に、最後の商談の内容を聞く」、「値上げの影響が出た可能性があります」→「価格表を変えた日を確かめる」。\n"
           "4. 【事実】にない出来事、理由、感想は summary に書かない。1文に使う事実は1つか2つ。別々の事実を「〜のため」「〜が要因で」とつながない。"),
    "zh": ("你是企业的销售企划人员。请只使用【事实】，用简体中文写给上司看的月报文字，只输出JSON。\n"
           "1. summary：按重要程度写3～4句，每句只写一件事。第一句写整体结果，必须写明是哪里影响了增减。\n"
           "2. 数字照抄【事实】，不计算，不取整。facts 填写所用事实的编号。顾客、商品等名称照原样写在「」里。\n"
           "3. guesses：对增减原因的推测1～3条。text 直接写原因，不写数字。check 写确认的方法，每条内容不同。例：“大客户可能换到了别的公司”→“向负责人询问最后一次商谈的内容”，“可能受到了涨价的影响”→“确认价格表的修改日期”。\n"
           "4. 【事实】中没有的事情、原因、感想，不写进 summary。一句只用一两个事实，不要用“因为”“受……影响”把不同的事实连在一起。\n5. 全部用简体中文，不要写日语句子。"),
    "en": ("You write the text of a monthly report for your manager in British English, using only the FACTS, and output JSON only.\n"
           "1. summary: 3 to 4 sentences, the most important first, one point each. The first sentence is the overall result. Then say what moved it most. If a fact says that somebody dropped to zero or started this month, say that too.\n"
           "2. Copy figures exactly as they are in the facts. Do not calculate or round. facts holds the numbers of the facts you used. Call every figure what the facts call it (costs are not sales) and write names as they are.\n"
           "3. guesses: 1 to 3 possible reasons why the total went the way the first fact says. Each one is about a customer, product, branch or cost that the facts name. text is the reason itself, without figures. check is how to confirm it, different for each. "
           "This is the style, for a bakery whose sales fell: \"The new café next door may have taken regular guests of the Mill Lane shop\" -> \"Ask the staff in Mill Lane who no longer comes\". Do not copy the bakery.\n"
           "4. Do not put events, reasons or opinions into summary that are not in the facts. Use one or two facts per sentence and do not link separate facts with \"because\" or \"due to\"."),
}
_HEADING = {"ja": "【事実】", "zh": "【事实】", "en": "FACTS"}
_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["summary", "guesses"], "properties": {
    "summary": {"type": "array", "minItems": 2, "maxItems": 4, "items": {"type": "object", "additionalProperties": False, "required": ["text", "facts"], "properties": {
        "text": {"type": "string"}, "facts": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"type": "integer"}}}}},
    "guesses": {"type": "array", "minItems": 1, "maxItems": 3, "items": {"type": "object", "additionalProperties": False, "required": ["text", "check"], "properties": {"text": {"type": "string"}, "check": {"type": "string"}}}}}}


def write(core: Core, item: dict, lines: list[str], lang: str, figures: int = 0) -> dict:
    """{"summary": [{text, facts}], "guesses": [{text, check}], "dropped": [{text, why}], "model"}; a sentence with a wrong number is left out.

    figures: how many of the first facts are key figures. What moved the first one says nothing about the others."""
    # no “”: a small model closes “ with the quotation mark that ends a JSON text
    source = "\n".join(f"[{i}] {line}" for i, line in enumerate(lines, 1)).translate({0x201C: "'", 0x201D: "'"} if lang == "en" else {0x201C: "「", 0x201D: "」"})
    raw, info = core.gateway.text([{"role": "system", "content": _SYSTEM.get(lang, _SYSTEM["en"])}, {"role": "user", "content": f"{_HEADING.get(lang, _HEADING['en'])}\n{source}"}],
                                  FEATURE, floor=item["level"], local_only=True, max_tokens=700, temperature=0, schema=_SCHEMA)
    try:
        data = json.loads(raw)
    except ValueError as exc:
        raise AIError("report_unreadable") from exc
    keep, dropped, costs = [], [], "spend" in roles.of(item.get("columns", []), item.get("name", ""))
    for s in data["summary"]:
        text = re.sub(r"\s*[\[［]\d+[\]］]", "", s["text"])        # 「（事実[1]）」: the references are shown by the program
        text = _tidy(re.sub(r"\s*[（(]\s*(?:事実|事实|facts?)?[\s\d,、]*[）)]", "", text, flags=re.I), lang)
        used, why, wrong = _basis(text, [n for n in dict.fromkeys(s["facts"]) if 1 <= n <= len(lines)], lines)
        if used and all(re.search("前年の同じ期間|去年同期", lines[n - 1]) and not re.search("前年同月|去年同月", lines[n - 1]) for n in used):
            text = text.replace("前年同月", "前年同期").replace("去年同月", "去年同期")        # the total of the year is compared with a period, not with a month
        if not why and not re.search(r"[。．.!！?？」”)）]$", text):
            why = "cut"
        if not why and re.search(r"\bfacts\b|【事[実实]】|事实中|事実に", text):         # "No new customers are mentioned in the facts."
            why = "no_fact"
        if not why and _BECAUSE.search(text) and any(1 < n <= figures for n in used):
            why = "mixed"
        if not why and lang != "ja" and _KANA.search(_NAME.sub("", _bare(text, lines))):
            why = "language"
        if not why and costs and _SALES.search(text) and not _SALES.search("\n".join(lines[n - 1] for n in used)):
            why = "name"
        if not why and _wrong_way(text, "\n".join(lines[n - 1] for n in used)):
            why = "way"
        if why:
            dropped.append({"text": text, "why": why, "numbers": wrong})
        elif text and all(text != k["text"] for k in keep):
            keep.append({"text": text, "facts": used})
    # a guess is about reasons; a figure in it would look like a fact
    guesses = [{"text": _tidy(g["text"], lang), "check": _tidy(g["check"], lang)} for g in data["guesses"] if g["text"].strip() and (lang == "ja" or not _KANA.search(_NAME.sub("", _bare(g["text"] + g["check"], lines)))) and not _FIGURE.search(g["text"])]
    return {"summary": keep, "guesses": guesses, "dropped": dropped, "model": info.get("model", "")}


def _tidy(text: str, lang: str) -> str:
    """Small models write 「2026 年 11 月」; Japanese and Chinese have no such blanks."""
    if lang != "ja":
        text = re.sub(r"「([^「」]*)」", r"“\1”", text)
    return text.strip() if lang == "en" else re.sub(r"(?<=[\d%]) (?=[\u3040-\u9fff])|(?<=[\u3040-\u9fff」]) (?=[\d「“])", "", text.strip())


_FIGURE = re.compile(r"\d\s*(?:%|％|per ?cent|円|件|ポイント|日元|个百分点)|[£$€¥￥]\s*\d|\d{1,3}(?:,\d{3})+", re.I)
_KANA = re.compile(r"[ぁ-ん]")
_SALES = re.compile(r"\b(?:sales|revenue|turnover|income|takings)\b|売上|销售|营业额", re.I)
_BECAUSE = re.compile(r"because|due to|caus(?:ed|ing)|driven (?:\w+ )?by|(?:as a |the )result of|owing to|thanks to|led to|explains?|要因|原因|ため|影響|によ[りる]|归因|由于|因为|影响|导致", re.I)


def _bare(text: str, lines: list[str]) -> str:
    """Without the names of the table, which stay Japanese in every language."""
    for name in {n for line in lines for n in _NAME.findall(line)}:
        text = text.replace(name, "")
    return text


_NAME = re.compile(r"[「“]([^」”]{2,40})[」”]")


def _missing(text: str, lines: list[str]) -> list[str]:
    """Numbers of the sentence that no line has. "£0" is right when the fact about the same name says that it dropped to zero."""
    zero = any(re.search("ゼロ|零|zero", line) and any(name in text for name in _NAME.findall(line)) for line in lines) or any(not value for line in lines for _, value in verify.numbers(line))
    return [n["number"] for n in verify.check_numbers(text, lines) if not re.fullmatch(r"0(?:\.0+)?", n["number"])] + ["0"] * (not zero and any(not value for _, value in verify.numbers(text)))


def _basis(text: str, cited: list[int], lines: list[str]) -> tuple[list[int], str, list[str]]:
    """(facts that carry the sentence, why it falls, wrong numbers). Every figure and every name of the sentence has to be
    in the facts it names, or else in at most two others. "Staff costs at Dunmere" needs one fact that is about both."""
    names = [n for n in dict.fromkeys(m for line in lines for m in _NAME.findall(line)) if n.lower() in text.lower()]
    names = [n for n in names if not any(n != o and n in o for o in names)]

    def covers(numbers: list[int]) -> bool:
        joined = [lines[n - 1] for n in numbers]
        return bool(numbers) and not _missing(text, joined) and all(any(n.lower() in j.lower() for j in joined) for n in names)
    wrong = _missing(text, lines)
    if wrong:
        return cited, "number", wrong
    if not cited:
        return [], "no_fact", []
    for one in names:
        for other in names:
            a, b = re.escape(one), re.escape(other)
            if one != other and re.search(rf"{a}[」”]?(?:の|的|'s |’s )(?:\w{{0,20}} ?[「“])?{b}|{b}[」”]? (?:at|in|of|for|from|by|to) (?:the )?(?:\w+ )?[「“]?{a}", text, re.I) and not any(one in line and other in line for line in lines):
                return cited, "mixed", []
    if covers(cited):
        return cited, "", []
    index = range(1, len(lines) + 1)
    better = next(([i] for i in index if covers([i])), None) or next(([i, j] for i in index for j in index if i < j and covers([i, j])), None)
    return (better, "", []) if better else (cited, "mixed", [])


_UP = re.compile(r"\b(?:increas\w*|r[io]sen?|rising|grew|grown|growth|higher|up|gained|climbed)\b|増|上回|伸び|上昇|プラス|增|高于|上升", re.I)
_DOWN = re.compile(r"\b(?:decreas\w*|f[ae]ll(?:en|ing)?|lower|down|dropped|declin\w*|shr[au]nk)\b|減|下回|落ち|低下|マイナス|下が|减|低于|下降", re.I)


def _wrong_way(text: str, cited: str) -> bool:
    """"rose" although the fact says that it fell. Only judged when both sides are clear."""
    up, down = bool(_UP.search(text)), bool(_DOWN.search(text))
    return up != down and bool(_UP.search(cited)) != bool(_DOWN.search(cited)) and up != bool(_UP.search(cited))


class Reports:
    def __init__(self, core: Core, tables: Tables, locales):
        self.core, self.tables, self.locales = core, tables, locales
        self._lock = threading.Lock()

    def _open(self):
        return self.tables._open()

    def create(self, set_id: int, month: str, lang: str, today: date, fiscal: int) -> dict:
        """Figures first: they are ready at once and complete without any AI."""
        if not re.fullmatch(r"\d{4}-(?:0[1-9]|1[0-2])", month):
            raise AIError("bad_input")
        item = self.tables.get(set_id)
        called = names(item, lang)
        data = build(item, month, self.tables, called, today, fiscal)
        said = facts(data, lang, self.locales)
        data["facts"], data["lang"] = [text for _, text in said], lang
        first = {kind: i for i, (kind, _) in reversed(list(enumerate(said, 1)))}
        data["summary"] = [{"text": said[first[kind] - 1][1], "facts": [first[kind]]} for kind in ("total", "ytd", "driver", "gone", "new") if kind in first]
        data["guesses"], data["dropped"], data["model"], data["note"] = [], [], "", ""
        data["extra"] = self._saved(item, data, called, fiscal)
        with self._open() as db:
            report_id = db.execute("INSERT INTO reports (created,set_id,month,state,data) VALUES (?,?,?,'figures',?)", (now(), set_id, month, json.dumps(data, ensure_ascii=False))).lastrowid
            db.commit()
        return self.get(report_id)

    def _saved(self, item: dict, data: dict, called: dict, fiscal: int) -> list[dict]:
        """The user's own saved questions, asked again for this month."""
        out = []
        for s in self.tables.saved():
            if s["set_id"] == item["id"] and len(out) < 6:
                plan = check_plan(s["plan"], item)
                old = plan["period"]
                if old and (date.fromisoformat(old["end"]) - date.fromisoformat(old["start"])).days <= 31:
                    plan["period"] = data["period"]
                try:
                    out.append({"name": s["name"], "plan": plan, "result": calculate.run(plan, item, self.tables, called, fiscal)})
                except AIError:
                    continue
        return out

    def write(self, report_id: int) -> dict:
        report = self.get(report_id)
        data = report["data"]
        with self._lock:
            try:
                data |= {**write(self.core, self.tables.get(report["set_id"]), data["facts"], data["lang"], len(data["kpis"])), "note": ""}
                if len(data["summary"]) < 2:        # too much was left out: the sentences of the program are better
                    data["summary"] = [{"text": data["facts"][0], "facts": [1]}, *data["summary"][:3]]
                state = "written"
            except AIError as exc:
                data["note"], state = exc.code, "figures"
            return self._save(report_id, data, state)

    def _save(self, report_id: int, data: dict, state: str) -> dict:
        with self._open() as db:
            db.execute("UPDATE reports SET data=?, state=? WHERE id=?", (json.dumps(data, ensure_ascii=False), state, report_id))
            db.commit()
        return self.get(report_id)

    def edit(self, report_id: int, summary: list[str] | None, guesses: list[dict] | None, confirmed: bool | None) -> dict:
        report = self.get(report_id)
        data = report["data"]
        if summary is not None:
            known = [*data["facts"], *(s["text"] for s in data["summary"] if not s.get("edited"))]

            def by_hand(text: str) -> dict:         # numbers typed by hand are looked up as well
                return {"edited": True, "unknown": [n["number"] for n in verify.check_numbers(text, known)]}
            old, edited = {s["text"]: s["facts"] for s in data["summary"]}, {s["text"]: s.get("edited") for s in data["summary"]}
            data["summary"] = [{"text": t.strip()[:1000], "facts": old.get(t.strip(), []), **({} if t.strip() in old and not edited.get(t.strip()) else by_hand(t))} for t in summary if t.strip()][:12]
        if guesses is not None:
            data["guesses"] = [{"text": str(g.get("text", ""))[:500], "check": str(g.get("check", ""))[:300]} for g in guesses if str(g.get("text", "")).strip()][:10]
        self._save(report_id, data, report["state"])
        if confirmed is not None:
            with self._open() as db:
                db.execute("UPDATE reports SET confirmed=? WHERE id=?", (int(confirmed), report_id))
                db.commit()
        return self.get(report_id)

    def get(self, report_id: int) -> dict:
        with self._open() as db:
            row = db.execute("SELECT * FROM reports WHERE id=?", (report_id,)).fetchone()
        if row is None:
            raise AIError("report_missing")
        return {**dict(row), "data": json.loads(row["data"]), "confirmed": bool(row["confirmed"])}

    def list(self) -> list[dict]:
        with self._open() as db:
            return [{"id": r["id"], "created": r["created"], "month": r["month"], "state": r["state"], "confirmed": bool(r["confirmed"]), "set": json.loads(r["data"])["set"]} for r in db.execute("SELECT * FROM reports ORDER BY id DESC LIMIT 50")]

    def delete(self, report_id: int) -> None:
        with self._open() as db:
            db.execute("DELETE FROM reports WHERE id=?", (report_id,))
            db.commit()
