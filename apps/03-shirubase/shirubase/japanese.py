"""What the program reads in Japanese regulations: the facts that can differ between two clauses, and references to other documents.
english.py has the same functions for English policies; rules_for() in conflicts.py chooses by the language of the text."""
from __future__ import annotations

import re

from ai_core import regulation

LEAST = .78             # similarity below which two clauses are about different things
CLOSE = 2               # only pairs in which code sees a difference
SURE = .843             # below this, what the model calls a contradiction is often about two different matters: shown as a suspicion
FOCUS = 0               # pairs are read in the order of their similarity alone
ALIKE = .3              # without a model: how alike two sentences have to be before their different numbers are worth showing
GENERAL = re.compile(r"^(?:目的|適用範囲|附則)$")      # clauses that every regulation has

_UNIT = r"円|営業日|か月|ヶ月|カ月|月(?!間)|週間|日間|日|年間|年|時間|時|分|秒|回|文字|桁|[%％]|割|人|名|歳|冊|台|枚|km|キロメートル|キログラム|kg|℃|度|メートル|件|点|段階|親等"
_QUANTITY = re.compile(rf"(\d[\d,]*(?:\.\d+)?)\s*(万|千)?\s*({_UNIT})")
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
_ITEMS = [re.compile(p) for p in (r"日当", r"宿泊|ホテル|宿代", r"交通費|運賃|乗車|タクシー", r"食事|食費|昼食|夕食", r"香典|弔慰", r"見舞", r"祝", r"有効期限|有効期間", r"保管|保存|廃棄", r"賞与|ボーナス", r"会議費", r"交際費|接待")]
_PARAGRAPH = re.compile(rf"(?m)^\s*[0-9０-９]{{1,2}}[ \u3000]+(?!(?:{_UNIT})(?:以|未|ま|前|後|間|ご|[をのにがはと、]))")
_KANJI = re.compile(rf"(?<![統同唯均単画第一二三四五六七八九十])([一二三四五六七八九十]+)(?=(?:{_UNIT})(?!般|部|定|緒|時的))")
_AMOUNT = re.compile(r"\d[\d,]*(?:\.\d+)?\s*(?:円|営業日|か月|ヶ月|日|年|時間|時|分|回|文字|%|％|割|人|名|歳|km|キロメートル)")
_STEP = re.compile(r"先に|まず|最初に|はじめに|最後に|その後|あとで|後で|(?:て|で)から|(?:した|の)後|(?:する|の|る)前に|次に")
_THING = re.compile(r"[\u3400-\u9fff々]{2,}|[ァ-ヶー]{3,}")
_TITLE = r"(?:就業規則|[\u3400-\u9fff々ァ-ヶー・A-Za-z]{2,24}?(?:規程|規則|規定|基準|細則|要領|マニュアル|手引き|手引|手順|ガイドライン|しおり))"
_NO = r"第\s*[0-9０-９一二三四五六七八九十百]+\s*条(?:\s*の\s*[0-9０-９]+)?|\d{1,2}\.\d{1,2}"
_REFERENCE = re.compile(rf"[「『]?(?P<title>{_TITLE})[」』]?(?:（[^）]*）)?(?:の|\s)*(?P<no>{_NO})?")
_OWN = re.compile(r"^(?:この|本|当該|各|会社の|関係する|関係|上記の?|他の|ほかの|そのほかの|別の|次の|新しい|旧)")


def quantities(text: str) -> list[tuple[float, str]]:
    """[(value, unit)]"""
    # 「2 年次有給休暇は」: the number of a paragraph, not two years
    out, text = [], _DATE.sub("", regulation.norm(_PARAGRAPH.sub("", text)))
    text = _KANJI.sub(lambda m: str(regulation.number(m[1])), text)
    text = re.sub(r"午後\s*(\d{1,2})\s*時", lambda m: f"{int(m[1]) % 12 + 12}時", text)
    text = _PER.sub("", text)
    for pattern, amount in _WORDS:
        text = pattern.sub(amount, text)
    for m in _QUANTITY.finditer(text):
        out.append((float(m[1].replace(",", "")) * {"万": 10_000, "千": 1_000, None: 1}[m[2]], _SAME_UNIT.get(m[3], m[3])))
    return out


def other_numbers(a: str, b: str) -> bool:
    qa, qb = quantities(a), quantities(b)
    if any({v for v, x in qa if x == u} != {v for v, x in qb if x == u} for u in {u for _, u in qa} & {u for _, u in qb}):
        return True
    da, db = ({v * _DAYS[u] for v, u in q if u in _DAYS} for q in (qa, qb))
    # 「5営業日」 and 「2週間」 can be compared; 「5年」 and 「5営業日」 are never about the same thing
    return bool(da and db and da != db and max(min(da), min(db)) <= 40 * max(1, min(*da, *db)))


def items(heading: str, text: str) -> set[int]:
    return {i for i, p in enumerate(_ITEMS) if p.search(heading)} or {i for i, p in enumerate(_ITEMS) if p.search(text)}


def other_actors(a: str, b: str, loose: bool) -> bool:
    pa, pb = set(_ACTOR.findall(a)), set(_ACTOR.findall(b))
    return bool(pa and pb and (pa != pb if loose else not (pa <= pb or pb <= pa)))


def allowed(a: str, b: str) -> bool:
    """One text forbids what the other allows or asks for."""
    fa, fb = bool(_FORBID.search(a)), bool(_FORBID.search(b))
    return fa != fb and bool(_ALLOW.search(a) or _ALLOW.search(b)) or fa and fb and bool(_ALLOW.search(a)) != bool(_ALLOW.search(b))


def other_order(a: str, b: str) -> bool:
    """「先に手袋を外し、その後でエプロン」 and 「まずエプロンを外し、最後に手袋」"""
    if not (_STEP.search(a) and _STEP.search(b)):
        return False
    a, b = regulation.norm(a), regulation.norm(b)
    both = [w for w in dict.fromkeys(_THING.findall(a)) if w in b]
    return any((a.index(x) < a.index(y)) != (b.index(x) < b.index(y)) for i, x in enumerate(both) for y in both[i + 1:])


def other_way(a: str, b: str) -> bool:
    return False        # only read in English


def sentences(text: str) -> list[str]:
    return [s.strip() for s in re.split(r"(?<=。)|\n", text) if len(s.strip()) > 5]


def alike(a: str, b: str) -> float:
    """Share of the pairs of characters that two sentences have in common, without their numbers."""
    def pairs(s: str) -> set[str]:
        s = re.sub(r"[\d\s、。,]", "", regulation.norm(s))
        return {s[i:i + 2] for i in range(len(s) - 1)}
    p, q = pairs(a), pairs(b)
    return 2 * len(p & q) / max(1, len(p) + len(q))


def amounts(text: str) -> set[str]:
    """Amounts as they are shown to a person: 「10,000円」"""
    found = {re.sub(r"[\s,]", "", m).replace("％", "%").replace("ヶ月", "か月") for m in _AMOUNT.findall(text)}
    return {re.sub(r"^\d{4,}", lambda m: f"{int(m[0]):,}", v) for v in found}


def _clause_no(text: str) -> str:
    m = re.match(r"第\s*(\S+?)\s*条(?:\s*の\s*(\S+))?$", text)
    return (f"第{regulation.number(m[1])}条" + (f"の{regulation.number(m[2])}" if m[2] else "")) if m else text


def references(text: str, titles: list[str] = ()) -> list[dict]:
    """[{title, no, words}]: 「出張旅費規程第9条の金額」"""
    out = []
    for m in _REFERENCE.finditer(text):
        title = re.sub(r"^(?:については|による|および|及び|または|又は|は|を|に|が|と|の|や|、)+", "", m["title"])
        title = re.split(r"(?:については|および|及び|または|又は|として|には|では)", title)[-1]
        if len(title) < 4 or _OWN.match(title) or title in ("規程", "規則", "関係規程"):
            continue
        out.append({"title": title, "no": _clause_no(m["no"]) if m["no"] else "", "words": m.group().strip("「『")})
    return out
