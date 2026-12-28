"""Contradictions between regulations.

1. Code picks the pairs that are worth reading: clauses of different documents that are about the same thing and in which
   something differs (an amount, a deadline, who decides, allowed or not). Most pairs never reach the model.
2. The local model reads one pair at a time and copies the two sentences that do not fit together.
3. Code checks that both sentences really stand there, and that it can see a difference between them itself (another
   number, another responsible person, allowed or not). Without that, nothing is shown as a finding: in the measurements
   this removed most of the wrong ones and none of the right ones.

Every pair is judged once and remembered, so a later run only reads what is new. Without a model, step 1 alone gives a
list of suspicions, and says that they are only that.
"""
from __future__ import annotations

import re

from ai_core import regulation

_UNIT = r"円|営業日|か月|ヶ月|カ月|月(?!間)|週間|日間|日|年間|年|時間|時|分|秒|回|文字|桁|[%％]|割|人|名|歳|冊|台|枚|km|キロメートル|キログラム|kg|℃|度|メートル|件|点|段階|親等"
_QUANTITY = re.compile(rf"(\d[\d,]*(?:\.\d+)?)\s*(万|千)?\s*({_UNIT})(以内|以上|以下|未満|まで|前|後|目|を超え|ごと)?")
_SAME_UNIT = {"ヶ月": "か月", "カ月": "か月", "年間": "年", "日間": "日", "％": "%", "名": "人", "桁": "文字"}
_DAYS = {"日": 1, "営業日": 1, "週間": 7, "か月": 30, "年": 365}
_ACTOR = re.compile(r"(?:所属長|上長|上司|社長|施設長|所長|店長|支店長|役員|取締役|管理者|責任者|産業医|[\u3400-\u9fffァ-ヶー]{1,6}(?:部長|課長|室長|係長|主任|部|課|室|センター|本部|委員会|担当者?|窓口|事務局))")
_FORBID = re.compile(r"(?:して|使っては?|用いては?|持ち込んでは?|受け取っては?|では?|ては?)(?:ならない|いけません|いけない|なりません)|禁止|禁ずる|禁じ|(?:認め|求め|受け取ら|使わ|行わ|支給し|出来|でき|使え|受け付け|持ち込め|用い|兼ね|貸し出さ|貸さ|払わ|し)(?:ない|ません|られない|られません)|不可|(?:不要|必要(?:は|が)?(?:ない|ありません))|いりません|要しない")
_ALLOW = re.compile(r"(?:でき|認め|使え|受け取れ|持ち込め|選べ|利用でき)(?:る|ます)|(?:て|で)も?(?:よい|よく、|いい|かまわない|かまいません|構わない|差し支えない)|(?:必要(?:と|で|が)|求める|しなければならない|する(?:こと|。)|ください|受ける|支給(?:する|します))")


# amounts that are written as a word
_WORDS = [(re.compile(p), v) for p, v in ((r"正午", "12時"), (r"(?<![\d一二三四五六七八九十])半額", "50%"), (r"全額", "100%"), (r"無料|無償", "0円"), (r"(?<!翌)前日", "1日前"), (r"当日|その日のうち", "0日"),
                                          (r"毎日", "1日ごと"), (r"毎週", "1週間ごと"), (r"毎月", "1か月ごと"), (r"毎年", "1年ごと"), (r"半年", "6か月"), (r"半月", "15日"))]
_DATE = re.compile(r"(?:\d{4}|令和\s*\d{1,2}|平成\s*\d{1,2})年\s*\d{1,2}月(?:\s*\d{1,2}日)?")      # when a rule starts is not what it says
_PER = re.compile(r"(?<!\d)1\s*(?:日|人|名|回|件|か月|時間|年|台)(?=\s*(?:に?つき|に?つい|あたり|当たり|\d|(?:又は|または|か|、)?半日|を?単位))")            # 「1日2,500円」: a price, not a period
# Two amounts can only contradict each other when they are about the same thing. The heading says it best.
_ITEMS = [re.compile(p) for p in (r"日当", r"宿泊|ホテル|宿代", r"交通費|運賃|乗車|タクシー", r"食事|食費|昼食|夕食", r"香典|弔慰", r"見舞", r"祝", r"有効期限|有効期間", r"保管|保存|廃棄", r"賞与|ボーナス", r"会議費", r"交際費|接待")]
_PARAGRAPH = re.compile(rf"(?m)^\s*[0-9０-９]{{1,2}}[ \u3000]+(?!(?:{_UNIT})(?:以|未|ま|前|後|間|ご|[をのにがはと、]))")
_KANJI = re.compile(rf"(?<![統同唯均単画第一二三四五六七八九十])([一二三四五六七八九十]+)(?=(?:{_UNIT})(?!般|部|定|緒|時的))")


def quantities(text: str) -> list[tuple[float, str, str]]:
    """[(value, unit, 以内 …)]"""
    # 「2 年次有給休暇は」: the number of a paragraph, not two years
    out, text = [], _DATE.sub("", regulation.norm(_PARAGRAPH.sub("", text)))
    text = _KANJI.sub(lambda m: str(regulation.number(m[1])), text)
    text = re.sub(r"午後\s*(\d{1,2})\s*時", lambda m: f"{int(m[1]) % 12 + 12}時", text)
    text = _PER.sub("", text)
    for pattern, amount in _WORDS:
        text = pattern.sub(amount, text)
    for m in _QUANTITY.finditer(text):
        value = float(m[1].replace(",", "")) * {"万": 10_000, "千": 1_000, None: 1}[m[2]]
        out.append((value, _SAME_UNIT.get(m[3], m[3]), m[4] or ""))
    return out


def items(heading: str, text: str) -> set[int]:
    return {i for i, p in enumerate(_ITEMS) if p.search(heading)} or {i for i, p in enumerate(_ITEMS) if p.search(text)}


_STEP = re.compile(r"先に|まず|最初に|はじめに|最後に|その後|あとで|後で|(?:て|で)から|(?:した|の)後|(?:する|の|る)前に|次に")
_THING = re.compile(r"[\u3400-\u9fff々]{2,}|[ァ-ヶー]{3,}")


def other_order(a: str, b: str) -> bool:
    """「先に手袋を外し、その後でエプロン」 and 「まずエプロンを外し、最後に手袋」"""
    if not (_STEP.search(a) and _STEP.search(b)):
        return False
    a, b = regulation.norm(a), regulation.norm(b)
    both = [w for w in dict.fromkeys(_THING.findall(a)) if w in b]
    return any((a.index(x) < a.index(y)) != (b.index(x) < b.index(y)) for i, x in enumerate(both) for y in both[i + 1:])


def tension(a: str, b: str, loose: bool = False) -> list[str]:
    """What differs between two texts: number | who | allowed | order. Empty = nothing that a reader could trip over.

    loose: for whole clauses, where one text may name the same people as the other and more."""
    out = []
    qa, qb = quantities(a), quantities(b)
    ua, ub = {u for _, u, _ in qa}, {u for _, u, _ in qb}
    days = lambda q: {v * _DAYS[u] for v, u, _ in q if u in _DAYS}      # noqa: E731
    shared = [u for u in ua & ub if {v for v, x, _ in qa if x == u} != {v for v, x, _ in qb if x == u}]
    da, db = days(qa), days(qb)
    # 「5営業日」 and 「2週間」 can be compared; 「5年」 and 「5営業日」 are never about the same thing
    if shared or da and db and da != db and max(min(da), min(db)) <= 40 * max(1, min(*da, *db)):
        out.append("number")
    pa, pb = set(_ACTOR.findall(a)), set(_ACTOR.findall(b))
    if pa and pb and (pa != pb if loose else not (pa <= pb or pb <= pa)):
        out.append("who")
    if bool(_FORBID.search(a)) != bool(_FORBID.search(b)) and (_ALLOW.search(a) or _ALLOW.search(b)) or bool(_FORBID.search(a)) and bool(_FORBID.search(b)) and bool(_ALLOW.search(a)) != bool(_ALLOW.search(b)):
        out.append("allowed")
    if other_order(a, b):
        out.append("order")
    return out


def candidates(rows: list[dict], similar, limit: int = 0, least: float = 0.0) -> list[dict]:
    """[{a, b, score, tension}], the most likely first. rows: valid clauses; similar(i, j) -> 0..1"""
    out = []
    for i, a in enumerate(rows):
        for j in range(i + 1, len(rows)):
            b = rows[j]
            if a["family"] == b["family"] or a["topic"] in ("目的", "適用範囲", "附則") or b["topic"] in ("目的", "適用範囲", "附則"):
                continue
            score = similar(i, j)
            if score < least:
                continue
            differs = tension(a["text"], b["text"], loose=True)
            if not differs:
                continue
            out.append({"a": a, "b": b, "score": score, "tension": differs})
    out.sort(key=lambda c: -c["score"])
    return out[:limit] if limit else out


def confirmed(a: dict, b: dict, qa: str, qb: str) -> list[str]:
    """What code itself sees as different in these two sentences of two clauses. Empty = not a contradiction."""
    differs = tension(qa, qb)
    if regulation.norm(a["title"]) in regulation.norm(qb) or regulation.norm(b["title"]) in regulation.norm(qa):
        return []       # 「在宅勤務規程第3条により、週4日まで」: it knows the other rule and says how the two fit together
    ia, ib = items(a["heading"], qa), items(b["heading"], qb)
    if differs == ["number"] and ia and ib and not ia & ib:
        return []       # 「保管は5年」 and 「有効期限は30日」
    return differs


def suspicion(a: dict, b: dict) -> tuple[str, str] | None:
    """Without a model: the two sentences that are most alike, when their numbers differ."""
    def sentences(text: str) -> list[str]:
        return [s.strip() for s in re.split(r"(?<=。)|\n", text) if len(s.strip()) > 5]

    def pairs(s: str) -> set[str]:
        s = re.sub(r"[\d\s、。,]", "", regulation.norm(s))
        return {s[i:i + 2] for i in range(len(s) - 1)}
    best, found = .3, None
    for x in sentences(a["text"]):
        for y in sentences(b["text"]):
            p, q = pairs(x), pairs(y)
            alike = 2 * len(p & q) / max(1, len(p) + len(q))
            if alike > best:
                best, found = alike, (x, y)
    return found if found and "number" in confirmed(a, b, *found) else None


# ---------------------------------------------------------------- the model reads one pair
LEAST = .78             # similarity below which two clauses are about different things
SURE = .843             # below this, what the model calls a contradiction is often about two different matters: shown as 「疑い」
RELATIONS = ("同じことについて、違う決まりを書いている", "同じ内容を、別の言い方で書いている", "片方が、もう片方より詳しく書いているだけ", "対象の人、物、場面が違う", "片方が、例外または相手の規程に従う内容")
_SCHEMA = {"type": "object", "additionalProperties": False, "required": ["a_rule", "b_rule", "difference", "relation", "topic"], "properties": {
    "a_rule": {"type": "string"}, "b_rule": {"type": "string"}, "difference": {"type": "string"}, "relation": {"type": "string", "enum": list(RELATIONS)}, "topic": {"type": "string"}}}
_SYSTEM = ("あなたは社内規程の点検係です。2つの条文を比べ、JSONだけを出力します。\n"
           "1. a_rule と b_rule：同じことを決めている1文を、それぞれの条文から一字一句そのまま書き写す。\n"
           "2. difference：2つの文の違いを1文で書く。{language}で書く。\n"
           "3. relation：2つの文の関係を選ぶ。\n"
           f"   「{RELATIONS[0]}」：金額、期限、回数、年齢、担当者、順番、できるかどうかが違い、社員がどちらに従えばよいか分からない。\n"
           f"   「{RELATIONS[3]}」：パートと正社員、国内と海外、別の書類や別の物など、当てはまる相手が重ならない。\n"
           f"   「{RELATIONS[4]}」：「ただし」「〜の場合を除く」「〜規程による」などで、使い分けが条文から分かる。\n"
           "4. topic：何についての決まりかを短い名詞で書く。{language}で書く。")


LANGUAGE = {"ja": "日本語", "zh": "简体中文", "en": "English"}


def _topic(text: str, a: dict, b: dict) -> str:
    """A noun for the heading. The model sometimes writes a sentence, or the name of one of the documents."""
    text = re.sub(r"(?:について)?(?:の(?:こと|違い))?(?:です|である)?[。.]*$", "", text.strip())
    return text[:60] if text and regulation.norm(text) not in (regulation.norm(a["title"]), regulation.norm(b["title"])) else a["topic"] or b["topic"]


def judge(core, a: dict, b: dict, language: str = "日本語") -> dict:
    """{conflict, a_quote, b_quote, topic, why, exact, model}"""
    import json

    from ai_core import verify
    user = "\n\n".join(f"【条文{x}】{r['title']}　{r['heading']}\n{r['text']}" for x, r in (("A", a), ("B", b)))
    level = max((a["level"], b["level"]), key=("public", "internal", "confidential").index)
    raw, info = core.gateway.text([{"role": "system", "content": _SYSTEM.replace("{language}", language)}, {"role": "user", "content": user}], "conflict", floor=level, local_only=True,
                                  max_tokens=380, temperature=0, schema=_SCHEMA)
    try:
        v = json.loads(raw)
    except ValueError:
        return {"conflict": False, "exact": False, "a_quote": "", "b_quote": "", "topic": "", "why": "", "relation": 1, "model": info.get("model", "")}
    if verify.quote_exists(v["a_rule"], b["text"]) and verify.quote_exists(v["b_rule"], a["text"]):
        v["a_rule"], v["b_rule"] = v["b_rule"], v["a_rule"]        # right sentences, wrong places
    exact = verify.quote_exists(v["a_rule"], a["text"]) and verify.quote_exists(v["b_rule"], b["text"])
    differs = confirmed(a, b, v["a_rule"], v["b_rule"])
    return {"conflict": v["relation"] == RELATIONS[0] and bool(differs), "relation": RELATIONS.index(v["relation"]), "exact": exact, "a_quote": v["a_rule"], "b_quote": v["b_rule"],
            "topic": _topic(v["topic"], a, b), "why": re.sub(r"条文\s*([AB])", lambda m: f"「{(a if m[1] == 'A' else b)['title']}」", v["difference"])[:200], "model": info.get("model", "")}
