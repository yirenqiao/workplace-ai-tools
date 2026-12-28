"""How questions in Japanese and Chinese are read: words and endings. English has rules of its own, see words_en.py.

The two languages have no blanks between the words, so this works with patterns on the whole question; what a pattern has used is taken out.
The names of the columns may be Japanese or English: 「先月の売上を支店ごとに」 finds Net amount and Branch as well.
"""
from __future__ import annotations

import re
import unicodedata
from datetime import date

from ai_core import periods

from . import roles
from .reading import Reading, date_column, grain_for
from .tables import Tables
from .tables import names as called

ASSUMED = "\u0002metric"       # marks that no word of the question named a figure
_GRAIN_WORDS = {"month": r"月別|月べつ|月ごと|月毎|月単位|月で区切|月によって|月ごと|毎月|月次|各月|月々|按月|每月", "day": r"日別|日べつ|日単位|日によって|日ごと|日毎|毎日|日次|按天|每天",
                "week": r"週別|週べつ|週単位|週で区切|週によって|週ごと|週毎|毎週|週次|按周|每周", "quarter": r"四半期(?:別|べつ|ごと|毎|単位|で区切|によって)|按季|每季", "year": r"年別|年べつ|年単位|年によって|年ごと|年毎|毎年|年次|年度別|年度ごと|按年|每年"}
_TREND = r"推移|変化|流れ|トレンド|動き|グラフにして|時系列|动向|走势|趋势|变化"
# what a column may be called (in Japanese or English) -> how people say it (Japanese, Chinese)
_SAY = {
    r"金額|売上|費用|amount|sales$|revenue": "売上 売上高 売上額 売上金額 売り上げ 売上げ 売りあげ 販売額 販売金額 販売高 売れた 売れている 売れてる 売れ行き 稼 実績 取引額 購入額 受注額 お買い上げ 買い上げ額 額 销售额 销售 营业额",
    r"金額|費用|経費|amount": "経費 費用 支出 出費 使った金額 かかった金額 费用 开支",
    r"原価|仕入|cost$|金額|amount": "コスト 仕入 仕入れ 仕入値 仕入額 仕入金額 原価 成本",
    r"粗利|利益|profit": "利益 利益額 粗利 粗利益 荒利 もうけ 儲 マージン 利润 毛利",
    r"粗利率|利益率|margin": "利益率 粗利率 粗利益率 マージン率 もうけの率 利润率 毛利率",
    r"平均単価|単価|price": "単価 値段 価格 売値 売価 单价",
    r"数量|個数|qty|quantity|units": "数量 個数 販売数 販売数量 売れた数 出荷数 数量",
    r"支店|店舗|営業所|拠点|部門|地域|branch|store|office|site": "支店 店 お店 店舗 拠点 営業所 事業所 支社 エリア 地域 分店 门店",
    r"部門|部署|支店|department|branch": "部門 部署 部 課 部门",
    r"顧客|得意先|取引先|客|customer|client": "顧客 客 客先 お客 お客さん お客様 お客さま 得意先 取引先 納入先 販売先 相手先 クライアント ユーザー 会社 企業 客户",
    r"担当|社員|氏名|sales person|rep$|staff": "担当者 担当 担当の人 営業担当 営業マン 営業さん 営業の人 営業社員 営業 セールス スタッフ メンバー 社員 だれ 誰 负责人 业务员",
    r"商品|品目|製品|品名|product|item": "商品 品物 製品 品目 商材 アイテム もの 売れ筋 产品",
    r"分類|カテゴリ|区分|費目|group|category|expense type": "商品分類 分類 カテゴリ カテゴリー 商品群 ジャンル 区分 種類 種別 类别 分类",
    r"費目|科目|項目|expense type": "費目 項目 科目 勘定科目 使い道 使いみち 经费项目",
}
_ALIKE = {word: "|".join(p for p, words in _SAY.items() if word in words.split()) for words in _SAY.values() for word in words.split()}
_SALES_WORDS, _COST_WORDS = (set(words.split()) - {"額"} for words in list(_SAY.values())[:2])
_GREW, _FELL = r"増え|増加|伸び|急増|上がっ|増し|增加|增长|上升", r"減っ|減少|落ち|下がっ|急減|減り|减少|下降"
_CHANGED = _GREW + "|" + _FELL + r"|変わっ|変化|変動|どう変わ"
_SMALL = set("今方時場合何人感見変増減急理由別毎年月日週度位中的按各请个和与用比前名给我看做成是在了有多少第番目件円万社数量内外他他分対間後先次回向")
_COUNT = r"件数|何件|回数|何回|注文数|取引数|伝票数|件(?:ぐらい|くらい)?(?:ある|あり|あった)|订单数|几笔|多少笔"
_DISTINCT = r"何人|何社|何種類|何店|(?P<c>\w{1,8}?)の?数(?!量|字)|多少(?:人|家|种)"
_AMOUNT_WORDS = r"数多く|数が多|数を多|何個|何本|何枚|何箱|個数|本数|枚数|販売数|数が出|数量|どれ(?:だけ|くらい|ぐらい)の数|几个"
_TOGETHER = r"(?:合わせ|あわせ|足し|まとめ)(?:て|た)|合計で|合算|一共"
_AVERAGE = r"平均|アベレージ|均值"
_MAX_ONE = r"(?:一番|いちばん|最も|もっとも|最(?=多|少|大|小|高|低)|トップ(?=は|の)|1位|首位|どこが|どれが|だれが|誰が|最多|最高|哪(?:个|家))"
_ASC = r"下から|少なかった|低かった|悪かった|安い|売れて(?:い)?ない|売れない|売れなかった|伸びて(?:い)?ない|少ない|低い|小さい|悪い|ワースト|下位|不振|落ち込|最少|最低|最差|最小|少的|低的|倒数"
_LEAVE_OUT = r"(?:さん|様|氏)?(?:支店|営業所|店|部)?(?:以外|を(?:除|のぞ|抜)(?:いた|いて|く|き)|を(?:外|はず)(?:した|して|す|し)|は(?:除|のぞ|抜)(?:いて|く|き)|(?:を|は)?抜き|を抜いた|之外)"
_RANKING = r"ランキング|順位|順(?:に|で|番)|並べ|(?:上|下)から|上位|下位|ベスト|ワースト|トップ|多い|少ない|高い|低い|大きい|小さい|多かった|少なかった|高かった|低かった|良かった|悪かった|よかった|わるかった|売れて(?:い)?る|売れた|稼い"
_EVERY = "(?:ごと|別|べつ|毎|単位|それぞれ|を比べ|を比較|で比較|で比べ|の内訳|の割合|の構成|の比率|ランキング|順)"
# 「教えて」「見たい」「買って」: one character with its ending. 「天気が」「返品された」 are content and stay.
# 「洗い物」「使い捨て手袋」 are nouns.
_VERB = re.compile(r"[お御]?(?<![\u3400-\u9fff々])[\u3400-\u9fff](?![いりみしきけえれち][\u3400-\u9fff])(?![はがをのにでとへもや])[\u3041-\u3096]+|お買い?上げ")
_IGNORED = re.compile(
    r"注文|取引|伝票|売上|売り上げ|教え|知り|見せ|出し|表示|作っ|作成|ください|下さい|お願い|グラフ|図|表|お金|金額|一覧|リスト|集計|合計|総額|総計|トータル|全体|全部|全社|データ|結果|数字|推移|変化|比較|内訳|割合|構成|比率|ランキング|順番|順|多い|少ない|高い|低い|大きい|小さい|一番|最も|"
    r"上位|下位|ベスト|ワースト|トップ|単位|以上|以下|未満|場合|感じ|状況|状態|確認|分析|平均|期間|日付|月次|年次|日次|週次|显示|多少|合计|趋势|走势|变化|不同|情况|统计|销售额|销售|比较")
_WORDS = re.compile(r"[\u3400-\u9fff々]+(?:(?:[りみしきけえれち]|い(?=物|[\u3400-\u9fff](?![\u3400-\u9fff]))|て(?=[\u3400-\u9fff]))[\u3400-\u9fff々]+)*|[\u30a1-\u30fa\u30fc]{2,}(?:[\u3400-\u9fff]{1,2}(?![\u3400-\u9fff]))?|[A-Za-z][A-Za-z\-]+|\d+(?:[.,]\d+)*")
_LEVELS = {"千": 1_000, "万": 10_000, "億": 100_000_000, "": 1}


_MEASURES = {w for p in list(_SAY)[:7] for w in _SAY[p].split()}


def clean(question: str) -> str:
    return unicodedata.normalize("NFKC", question).strip()


def foreign(item: dict) -> set[str]:
    """Words that this table must not answer: 「売上」 is not the 金額 of a table of costs, and the other way round."""
    found = roles.of(item["columns"], item["name"])
    return _SALES_WORDS if "spend" in found else _COST_WORDS if "sales" in found and not re.search(r"経費|費用|支出|expense", " ".join(c["name"] for c in item["columns"]), re.I) else set()


def _match(word: str, names: list[str]) -> str | None:
    """The column that an everyday word means."""
    for name in names:
        if word == name:
            return name
    pattern = _ALIKE.get(word) or _ALIKE.get(word.lower())
    if pattern:
        for choice in pattern.split("|"):       # 商品 rather than 商品分類
            hits = [n for n in names if re.search(choice, n, re.I)]
            if hits:
                return min(hits, key=lambda n: (n.lower() != choice.lower(), len(n)))
    return next((n for n in names if len(word) >= 2 and (word in n or n in word)), None)


def score(question: str, items: list[dict], tables: Tables) -> list[float]:
    """How well each table fits: its name, columns and contents that occur in the question."""
    q = clean(question)
    found = {i["id"]: [f for f in _forms(i, [c["name"] for c in i["columns"] if c["kind"] == "text"], tables, q) if f[0] in q] for i in items}
    elsewhere = {i["id"]: {f[0] for other, forms in found.items() if other != i["id"] for f in forms} for i in items}

    def points(item: dict) -> float:
        out = 3.0 * sum(part in q for part in re.split(r"明細|データ|一覧|表|_|\s", item["name"]) if len(part) >= 2)
        known = {c["name"]: 2.0 * (c["name"] in q) for c in item["columns"]}
        for column in {column for form, _, column in found[item["id"]]}:       # a word that only this table has says the most
            out += 3.5 if any(c == column and form not in elsewhere[item["id"]] for form, _, c in found[item["id"]]) else 1.5
        strange = foreign(item)
        for word, pattern in _ALIKE.items():
            if word in q and word not in strange:       # the first name in the list is the closest one
                for i, choice in enumerate(pattern.split("|")):
                    for name in known:
                        if re.search(choice, name, re.I):
                            known[name] = max(known[name], 1.2 - .3 * min(i, 3))
        out += 3.5 * any(w in q for w in tables.words(item["id"]))        # a word that was learned for this table
        return out + sum(known.values()) + sum(1.5 for w in ("経費", "費用", "支出", "コスト", "费用") if w in q and "spend" in roles.of(item["columns"], item["name"]))
    return [points(i) for i in items]


def read(question: str, item: dict, tables: Tables, today: date, fiscal: int = 4) -> Reading:
    """The plan that the words themselves give, and the words that ended up nowhere."""
    q, strange, columns = clean(question), foreign(item), [c["name"] for c in item["columns"]]
    plan, used = by_rules(question, item, tables, today, fiscal)

    def remaining(plan: dict, understood: list[str]) -> tuple[list[str], list[str]]:
        left = unused_words(q, plan, used | set(understood), item)
        generic = [w for w in left if w in _ALIKE and w not in strange or w in columns]       # 「〜の商品」: says nothing new
        return [w for w in left if w not in generic or not (plan["by"] or plan["filters"])], [w for w in left if w not in generic and w not in strange]
    return Reading(plan, ASSUMED in used, remaining)


def by_rules(question: str, item: dict, tables: Tables, today: date, fiscal: int = 4) -> tuple[dict, set[str]]:
    """The plan that the words themselves give, and the words that were used for it."""
    q, used = clean(question), set()
    plan = {"set_id": item["id"], "metrics": [], "by": [], "filters": [], "period": None, "compare": "", "order": "desc", "top": 0, "chart": "auto"}
    dates, texts = date_column(item), [c["name"] for c in item["columns"] if c["kind"] == "text"]
    rest = q

    def take(words: str) -> None:
        nonlocal rest
        used.add(words)
        rest = rest.replace(words, "\u0001" * 1, 1)

    if dates:
        kind, words = periods.compare_in(q)
        found = periods.find(q, today, fiscal)
        if kind and found is None:      # 「前年比は？」 without a period: the last full month
            start = periods.add_months(today.replace(day=1), -1)
            found = {"start": start.isoformat(), "end": today.replace(day=1).isoformat(), "words": ""}
        if kind:
            plan["compare"] = kind
            take(words)
        if found:
            plan["period"] = found
            if found["words"]:
                take(found["words"])

    # words that stand in the data
    asked = rest
    for form, value, column in _forms(item, texts, tables, rest):
        if form in rest and not any(form in c and c in rest for c in texts):
            # 「AとBを除いて」 leaves out both
            op = "not" if re.search(re.escape(form) + rf"(?:さん|様)?(?:支店|営業所|店)?(?:(?:と|や|、|・)[^\sをのがはで。、]{{1,16}}?){{0,3}}{_LEAVE_OUT}", asked) else "is"
            same = next((f for f in plan["filters"] if f["column"] == column and f["op"] == op), None)
            if same:
                same["value"].append(value)
            else:
                plan["filters"].append({"column": column, "op": op, "value": [value]})
            around = re.search(re.escape(form) + rf"(?:{_LEAVE_OUT}|さん|様|支店|営業所|店|部)?", rest)
            take(around.group())

    # what to group by
    for grain, pattern in _GRAIN_WORDS.items():
        m = re.search(pattern, rest, re.I)
        if m and dates:
            plan["by"].append({"column": dates, "grain": grain})
            take(m.group())
            break
    for ending in {t[-2:]: t for t in reversed(texts) if len(t) > 2}.items():       # 「どの分類」 for 商品分類
        if ending[0] not in texts and ending[0] not in _ALIKE:
            rest = re.sub(rf"(どの|各|一番|最も){ending[0]}", rf"\g<1>{ending[1]}", rest)
            rest = re.sub(rf"(?<![\u3400-\u9fff]){ending[0]}(?=ごと|別|毎)", ending[1], rest)
    if re.search(r"何を|なにを|何が|なにが", rest) and (thing := _match("品物", texts)):
        rest = re.sub(r"何を|なにを|何が|なにが", f"どの{thing}", rest, count=1)
        used |= {"何を", "何が", "なにを", "なにが"}
    strange = foreign(item)
    words = sorted({*texts, *(w for w, p in _ALIKE.items() if any(re.search(p, t, re.I) for t in texts))}, key=len, reverse=True)
    one = re.search(_MAX_ONE + r"|多い|少ない|高い|低い|大きい|小さい|増えた|減った|伸びた|落ちた", rest, re.I)
    for word in words:
        for pattern in (re.escape(word) + _EVERY, rf"(?:各|どの|每个?|按|哪个|哪家){re.escape(word)}",
                        re.escape(word) + r"(?=(?:は|が|の中で|で)?.{0,8}" + _MAX_ONE + ")" if one else r"(?!)", f"(?:{one.re.pattern})" + r".{0,10}" + re.escape(word) if one else r"(?!)",
                        r"(?:上位|ベスト|トップ|下位|ワースト)?\s*\d+\s*(?:位|つ|個|件|社|人|名)?の?" + re.escape(word), re.escape(word) + r"の?(?:上位|ベスト|トップ|下位|ワースト|top)\s*\d+"):
            m = re.search(pattern, rest, re.I)
            if m:
                column = _match(word, texts)
                if column and all(b["column"] != column for b in plan["by"]) and len(plan["by"]) < 2:
                    plan["by"].append({"column": column, "grain": ""})
                    take(word)
                break
    m = re.search(r"(\S{1,6}?)(?:と|×|x|かける)(\S{1,6}?)(?:の|で|別の?)?(?:クロス|掛け合わせ|マトリ|組み合わせ)", rest)
    if m:       # 「支店と商品分類のクロスで」
        pair = [next((t for t in sorted(texts, key=len, reverse=True) if t in g), None) or next((_match(w, texts) for w in _ALIKE if w in g), None) for g in m.groups()]
        if all(pair) and pair[0] != pair[1]:
            plan["by"] = [{"column": c, "grain": ""} for c in pair]
            take(m.group())
    if dates and not any(b["grain"] for b in plan["by"]):
        m = re.search(_TREND, rest, re.I)
        if m and len(plan["by"]) < 2:
            plan["by"].insert(0, {"column": dates, "grain": grain_for(plan["period"])})
            take(m.group())

    m = re.search(r"(?:上位|ベスト|トップ|下位|ワースト|前|top|bottom|best|worst|(?:上|下)から)\s*(\d{1,3})\s*(?:つ|個|件|社|人|名|位|店|か所|品)?|(\d{1,3})\s*(?:位|つ|件|社|人|名|品)まで|(?:順に|順で|高い|多い|少ない|低い)[^\d]{0,8}(\d{1,3})(?:つ|個|件|社|人|名|位|店|品)(?!以)", rest, re.I)
    ranked = re.search(_RANKING + "|" + _MAX_ONE, rest, re.I)
    if m:
        ranked = m
        plan["top"] = min(100, int(m[1] or m[2] or m[3]))
        take(m.group())
    if re.search(_ASC, q, re.I):
        plan["order"] = "asc"
    if plan["by"] and not plan["top"] and (m := re.search(r"(?<!\d)(\d{1,2})\s*(?:つ|社|人|名|品|店舗|か所|個)(?:ほど|くらい|ぐらい|だけ)?(?:を)?(?=教|出|見|挙|あげ|知|選|リスト|お願|$|。)", rest)):
        plan["top"] = int(m[1])        # 「費目を3つ教えて」
        take(m.group())
    if any(b["grain"] for b in plan["by"]):
        plan["order"] = "group"
    if not plan["by"] and ranked:       # a ranking is always a ranking of something
        when = re.search(r"何(?P<a>月|曜日|日|週|年)|(?P<b>月|日|週|年)(?:は|って|が)?(?:いつ|どこ|どれ|何)|(?P<c>いつ)", rest)
        unit = {"月": "month", "日": "day", "週": "week", "年": "year", "いつ": "month", None: ""}.get(next((g for g in when.groups() if g), None), "") if when else ""
        near = [(abs(m.start() - ranked.start()), -len(w), w) for w in words if (m := re.search(re.escape(w), rest, re.I)) and w not in _MEASURES]
        if when and unit and dates:
            plan["by"].append({"column": dates, "grain": unit})
            plan["order"] = "group"
            take(when.group())
        elif near and (column := _match(min(near)[2], texts)):
            plan["by"].append({"column": column, "grain": ""})
            take(min(near)[2])
    several = next((f for f in plan["filters"] if f["op"] == "is" and len(f["value"]) > 1), None)
    if plan["period"] and plan["period"].get("several") and len(plan["by"]) < 2 and not any(b["grain"] for b in plan["by"]):
        plan["by"].insert(0, {"column": dates, "grain": plan["period"]["several"]})        # 「2025年と2026年」「10月と11月」
        plan["order"] = "group"
    if (m := re.search(_TOGETHER, rest, re.I)):
        take(m.group())
    elif several and len(plan["by"]) < 2 and all(b["column"] != several["column"] for b in plan["by"]):       # 「東京と大阪を比べて」
        plan["by"].append({"column": several["column"], "grain": ""})
    if dates and re.search(_CHANGED, rest, re.I) and not any(b["grain"] for b in plan["by"]):
        # 「急に増えた」 only makes sense against something: the period before
        if not plan["period"]:
            start = periods.add_months(today.replace(day=1), -1)
            plan["period"] = {"start": start.isoformat(), "end": today.replace(day=1).isoformat(), "words": ""}
        plan["compare"] = plan["compare"] or "previous"
        for order, words in (("up", _GREW), ("down", _FELL)):
            if m := re.search(words, rest, re.I):
                plan["order"] = order
                if rest[m.end():m.end() + 1] != "率":          # 「増加率」 stays one word
                    used.add(m.group())
                break

    # what to measure
    ids = {name: key for key, name in called(item, "ja").items()}
    numbers = [c["name"] for c in item["columns"] if c["kind"] == "number"]
    average = re.search(_AVERAGE + r"|(?:1|一)?(?:件|回|注文|伝票|取引)(?:あたり|当たり|につき)", rest, re.I)
    for name in sorted(ids, key=len, reverse=True):
        own = name.startswith(("粗利", "客単価", "平均単価")) or ids[name].startswith("own:")
        if own and name in rest:
            plan["metrics"].append(ids[name])
            take(name)
    if not plan["metrics"] and average and re.search(r"いくら|値段|単価|価格|売値", rest) and not re.search(r"(?:件|回|人|社|月|日|注文|伝票|取引)(?:あたり|当たり|につき|の?平均)|売上|売り上げ|金額", rest):
        priced = next((i for n, i in ids.items() if n == "平均単価"), None) or next((f"avg:{n}" for n in numbers if "単価" in n), None)
        if priced:
            plan["metrics"].append(priced)
    if not plan["metrics"]:
        for word in ("利益率", "margin", "利润率"):
            if word in rest and (hit := next((i for n, i in ids.items() if n.endswith("率")), None)):
                plan["metrics"].append(hit)
                take(word)
    if not plan["metrics"] and re.search(_COUNT, rest, re.I):
        take(re.search(_COUNT, rest, re.I).group())
        plan["metrics"].append("count")
    amount = next((n for n in numbers if re.search(r"数量|個数", n)), None)
    if not plan["metrics"] and amount and (m := re.search(_AMOUNT_WORDS, rest, re.I)):
        plan["metrics"].append(f"avg:{amount}" if average else f"sum:{amount}")
        take(m.group())
    counted = next(((w, m) for w in words if not plan["metrics"] and w not in _MEASURES and (m := re.search(re.escape(w) + "の?数(?!量|字)", rest))), None)
    if counted and (column := _match(counted[0], texts)):       # 「取引先数」
        plan["metrics"].append(f"distinct:{column}")
        take(counted[1].group())
    m = re.search(_DISTINCT, rest, re.I) if not plan["metrics"] else None
    if m:
        word = m["c"] or ""
        named = next((t for t in sorted(texts, key=len, reverse=True) if t in q), None)
        column = {"何人": named or _match("担当", texts), "何社": _match("客", texts), "何種類": named or _match("品物", texts)}.get(m.group()[:3]) or (_match(word, texts) if word else None)
        if column:
            plan["metrics"].append(f"distinct:{column}")
            take(m.group())
    if not plan["metrics"]:
        candidates = sorted({*numbers, *(_MEASURES - strange)}, key=len, reverse=True)
        for word in candidates:
            if re.search(re.escape(word) + "(?!率)", rest):
                column = word if word in numbers else _match(word, [*numbers, *(n for n in ids if ids[n].startswith("own:"))])
                if column in ids:
                    plan["metrics"].append(ids[column])
                elif column in numbers:
                    want = f"avg:{column}" if average or f"sum:{column}" not in ids.values() else f"sum:{column}"
                    plan["metrics"].append(want)
                else:
                    continue
                take(word)
                break
    if average:
        used.add(average.group())
    if not plan["metrics"]:
        plan["metrics"] = [item["metrics"][0]["id"]]
        used.add(ASSUMED)

    m = re.search(r"(\d+(?:[.,]\d+)?)\s*([千万億]?)円?\s*(以上|以下|未満|を超え|より多|より少)", rest)
    if m and numbers:
        limit = float(m[1].replace(",", "")) * _LEVELS[m[2]]
        money = next((x["a"]["column"] for x in item["metrics"] if x["format"] == "money" and x["a"]["agg"] == "sum"), None) if re.search(r"[千万億]?円|万", m.group()) else None
        plan["filters"].append({"column": next((n for n in numbers if n in q), money or next((x["a"]["column"] for x in item["metrics"] if x["id"] == plan["metrics"][0] and x["a"]["column"] in numbers), numbers[0])),
                                "op": {"以上": "gte", "以下": "lte", "未満": "lt", "より少": "lt"}.get(m[3], "gt"), "value": [int(limit) if limit == int(limit) else limit]})
        take(m.group())
    if one and plan["by"] and not plan["top"]:
        used.add(one.group())
    return plan, used


def _forms(item: dict, texts: list[str], tables: Tables, question: str) -> list[tuple[str, str, str]]:
    """(how it stands in the question, the word in the data, its column), the longest first.

    People write 「木村さん」 for 木村 拓海, 「床用ワックス」 for 床用ワックス 18L, 「広告費」 for 広告宣伝費 and
    「マスク・手袋」 for 手袋・マスク. A short form only counts when it fits a single word of the column."""
    out, runs = [], [w for w in re.findall(r"[\u3400-\u9fff々\u30a1-\u30fa\u30fc]{3,}", question)]
    for column in texts:
        words = [(v, clean(str(v))) for v in tables.values(item, column)]
        loose: dict[str, set[str]] = {}
        for value, word in words:
            if len(word) >= 2:
                out.append((word, value, column))
            short = {re.sub(r"(?:支店|営業所|店|課|部|株式会社|\(株\))$", "", word), word.split(" ")[0]}
            parts = [p for p in re.split(r"[・/、]", word) if p]
            if len(parts) == 2:
                short |= {f"{parts[1]}{sep}{parts[0]}" for sep in "・と/、"} | {f"{parts[0]}{sep}{parts[1]}" for sep in "と/、"}
            for run in runs:
                for size in range(len(run), 2, -1):
                    for i in range(len(run) - size + 1):
                        piece = run[i:i + size]
                        if len(word) > size and (word.startswith(piece[:2]) and word.endswith(piece[-1]) or word.endswith(piece)) and _inside(piece, word):
                            short.add(piece)
            for form in short:
                if len(form) >= 2 and form != word:
                    loose.setdefault(form, set()).add(value)
        out += [(form, next(iter(values)), column) for form, values in loose.items() if len(values) == 1 and form in question]
    return sorted(out, key=lambda x: -len(x[0]))


def _inside(short: str, word: str) -> bool:
    letters = iter(word)
    return all(ch in letters for ch in short)


def unused_words(question: str, plan: dict, used: set[str], item: dict) -> list[str]:
    """Content words of the question that are not reflected in the plan."""
    rest = question
    ids = called(item, "ja")
    parts = [p["column"] for m in item["metrics"] if m["id"] in plan["metrics"] for p in (m["a"], m.get("b")) if p and p["column"]]
    names = [*(b["column"] for b in plan["by"]), *parts, *(f["column"] for f in plan["filters"]), *(str(v) for f in plan["filters"] for v in f["value"]), *(ids.get(m, "") for m in plan["metrics"])]
    chosen = " ".join(names)
    # 「原価率」 is not 原価: a rate that no figure of the table gives has to be named as a whole
    rates = [w for w in re.findall(r"[\u3400-\u9fff]{2,4}率", rest) if w not in chosen and not re.search(r"増減率|伸び?率|成長率|比率|増加率|減少率|利益率|粗利率", w)]
    for w in rates:
        rest = rest.replace(w, " ")
    for words in sorted(used, key=len, reverse=True):
        if words:
            rest = rest.replace(words, " ")
    for part in re.split(r"明細|データ|一覧|表", item["name"]):
        if part:
            rest = rest.replace(part, " ")
    names += [n[-2:] for n in names if len(n) > 3] + [n[:2] for n in names if len(n) > 3]        # 「分類」 for 商品分類
    for name in sorted(filter(None, names), key=len, reverse=True):
        rest = rest.replace(name, " ")
    strange = foreign(item)
    odd = [w for w in sorted(strange, key=len, reverse=True) if w in rest]
    if odd:         # 「売上」, asked of the table of costs
        rates.append(odd[0])
    for w in odd:
        rest = re.sub(w, " ", rest, flags=re.I)
    for word, pattern in sorted(_ALIKE.items(), key=lambda x: -len(x[0])):
        if re.search(pattern, chosen, re.I):
            rest = rest.replace(word, " ")
    for pattern in (*_GRAIN_WORDS.values(), _TREND, _MAX_ONE, _ASC, _AVERAGE):
        rest = re.sub(pattern, " ", rest, flags=re.I)
    rest = _VERB.sub(" ", rest)
    out = rates
    for word in _WORDS.findall(rest):
        left = _IGNORED.sub("", word)
        if left and not all(ch in _SMALL for ch in left):
            out.append(word)
    return list(dict.fromkeys(out))


def resembles(value: str, words: list[str]) -> bool:
    """Whether a word of the data shares a letter with the unknown words. In Japanese and Chinese one letter already says something."""
    return bool(set("".join(words)) & set(clean(value)))
