"""Do two questions ask for exactly the same thing? Plain rules, no AI.

Vectors find questions that look alike, but they cannot tell 「3日」 from 「4日」 or 「できる」 from 「できない」: such pairs are often
nearer to each other than two honest paraphrases. So a vector only proposes. This module decides, and it says no when in doubt:

read()     takes a question apart: numbers, times, names and other words, negation, the kind of question, who does what to whom
compare()  every part has to agree. What does not agree is returned, so that a person can see why an old answer was not used.
"""
from __future__ import annotations

import json
import re
import threading
import unicodedata
from datetime import date, timedelta
from functools import lru_cache
from pathlib import Path

from . import wording

HERE = Path(__file__).resolve().parent
_lock = threading.Lock()
_QUOTE = re.compile(r"「([^」]+)」|『([^』]+)』|“([^”]+)”|\"([^\"]+)\"|《([^》]+)》")
_KANA = re.compile(r"[ぁ-んァ-ヶ]")
_HAN = re.compile(r"[一-龥々]")


def normal(text: str) -> str:
    """The form in which two questions count as literally the same."""
    text = unicodedata.normalize("NFKC", text).lower()
    text = re.sub(r"[\s\u3000]+", " ", text).strip()
    text = re.sub(r"(?<=[^\x00-\x7f]) | (?=[^\x00-\x7f])", "", text)
    return re.sub(r"[。．.!?！？、,\s]+$", "", text)


def language(text: str, hint: str = "ja") -> str:
    if _KANA.search(text):
        return "ja"
    if _HAN.search(text):
        return hint if hint in ("ja", "zh") else "zh"
    return "en" if re.search(r"[A-Za-z]{2}", text) else hint


# ---------------------------------------------------------------- numbers and times
_DIGIT = {c: i for i, c in enumerate("〇一二三四五六七八九")} | {"零": 0, "两": 2, "壱": 1, "弐": 2, "参": 3}
_UNIT = {"十": 10, "百": 100, "千": 1000}
_BIG = {"万": 10 ** 4, "億": 10 ** 8, "亿": 10 ** 8, "兆": 10 ** 12}
_COUNTERS = "四半期|年度|年間|年|か月|月|週間|週|日間|日|時間|時|分|秒|名|人|回|件|個|枚|台|号|階|本|社|歳|才|円|泊|行|列|割|倍|度|番|位|点|冊|部|級|期|次|章|条|項|万|億|千|キロ|トン|種|つ|社員|营业日|个|天|周|元|号|层|楼|岁|次|条|页|小时|分钟|折|元|人|名|台|份|张|家|级|季度|%|割|吨|公斤|kg|斤"


def _han_number(s: str) -> str:
    if not re.search(r"[十百千万億亿兆]", s):
        return "".join(str(_DIGIT[c]) for c in s)
    total = part = digit = 0
    for c in s:
        if c in _DIGIT:
            digit = _DIGIT[c]
        elif c in _UNIT:
            part += (digit or 1) * _UNIT[c]
            digit = 0
        else:
            total += (part + digit or 1) * _BIG[c]
            part = digit = 0
    return str(total + part + digit)


def numbers_plain(text: str) -> str:
    """Kanji numbers become digits, 5万 becomes 50000, 1,000 becomes 1000, 半年 becomes 6か月."""
    text = re.sub(r"(?<=\d),(?=\d{3})", "", text)
    text = re.sub(r"(?<=[\d一二三四五六七八九十数何])[ヶケヵカ箇か个](?=月)", "か", text)
    text = re.sub(rf"(?!四半期)[〇零一二三四五六七八九十百千万億亿两]+?(?=四半期)|(?!四半期)[〇零一二三四五六七八九十百千万億亿两]+(?=(?:{_COUNTERS}|円))", lambda m: _han_number(m.group()) if not re.fullmatch(r"[万千億亿百]", m.group()) else m.group(), text)
    text = re.sub(r"第([一二三四五六七八九十]+)", lambda m: "第" + _han_number(m[1]), text)
    text = re.sub(r"(\d+(?:\.\d+)?)([万億亿千])", lambda m: f"{float(m[1]) * (_BIG | _UNIT)[m[2]]:.0f}", text)
    text = re.sub(r"半年(?:間)?", "6か月", text)
    text = re.sub(r"(\d+)年6か月|(\d+)年半", lambda m: f"{int(m[1] or m[2]) * 12 + 6}か月", text)
    text = re.sub(r"第?([1-4])(?:四半期|季度)|(?<![a-z\d])q([1-4])(?!\d)|(?<!\d)([1-4])q(?![a-z\d])|\b(first|second|third|fourth) quarter", lambda m: f" {m[1] or m[2] or m[3] or ' first second third fourth'.split(' ').index(m[4])}四半期 ", text)
    return re.sub(r"パーセント|百分の|percent\b|per cent\b", "%", text)


def _month(y: int, m: int) -> str:
    y, m = y + (m - 1) // 12, (m - 1) % 12 + 1
    return f"{y}-{m:02d}"


def times(text: str, today: date, fiscal: int = 4) -> tuple[list[str], str]:
    """Words such as 先月 mean another month a month later. They become fixed dates here, seen from the day of the question."""
    found: list[str] = []
    monday = today - timedelta(days=today.weekday())
    fy = today.year if today.month >= fiscal else today.year - 1
    quarter = (today.month - fiscal) % 12 // 3 + 1
    y, m = today.year, today.month

    def put(value: str):
        def do(_m):
            found.append(value)
            return " "
        return do
    table = [
        (r"先々月|上上个?月|month before last", _month(y, m - 2)), (r"先月|前月(?!比|同)|上个?月|last month|previous month", _month(y, m - 1)), (r"今月|当月|本月|这个?月|this month", _month(y, m)), (r"再来月", _month(y, m + 2)), (r"来月|翌月|下个?月|next month", _month(y, m + 1)),
        (r"先々週|上上周", f"w{monday - timedelta(14)}"), (r"先週|上个?周|last week", f"w{monday - timedelta(7)}"), (r"今週|本周|这个?周|this week", f"w{monday}"), (r"再来週", f"w{monday + timedelta(14)}"), (r"来週|翌週|下个?周|next week", f"w{monday + timedelta(7)}"),
        (r"昨年度|前年度|去年度|上(?:一)?(?:个)?财年|last fiscal year", f"fy{fy - 1}"), (r"今年度|本年度|今期|当期|本财年|this fiscal year", f"fy{fy}"), (r"来年度|翌年度|来期|下(?:一)?(?:个)?财年|next fiscal year", f"fy{fy + 1}"), (r"前期(?!比)", f"fy{fy - 1}"),
        (r"前四半期|上(?:个)?季度|last quarter", f"q{fy * 4 + quarter - 1}"), (r"今四半期|当四半期|本季度|这个季度|this quarter", f"q{fy * 4 + quarter}"), (r"来四半期|下(?:个)?季度|next quarter", f"q{fy * 4 + quarter + 1}"),
        (r"一昨年|おととし|前年の前|前年度の前", f"y{y - 2}"), (r"昨年|去年|last year", f"y{y - 1}"), (r"今年|本年|this year", f"y{y}"), (r"(?<!再)下一年|(?<!再)翌年", f"y{y + 1}"), (r"再来年|后年", f"y{y + 2}"), (r"来年|明年|next year", f"y{y + 1}"),
        (r"一昨日|おととい|前天", f"d{today - timedelta(2)}"), (r"昨日|きのう|昨天|yesterday", f"d{today - timedelta(1)}"), (r"明後日|あさって|后天|day after tomorrow", f"d{today + timedelta(2)}"), (r"明日|あした|明天|tomorrow", f"d{today + timedelta(1)}"),
        (r"今日中|今日|本日|きょう|今天|today|tonight", f"d{today}"),
        # what is true "now" is only surely true on the same day
        (r"現時点|現在|今現在|いまのところ|最新の?|直近|最近|今のところ|(?<![只昨])今(?=の|は|、|すぐ)|いま(?=の|は)|目前|现在|最新|最近|当前|right now|currently|\bnow\b|latest|recent(?:ly)?|so far|at the moment|\bcurrent\b", f"now{today}"),
    ]
    # 「過去3か月」「last 3 months」 end today
    text = re.sub(r"(?:過去|この|ここ|直近|过去|最近|近|(?:past|last) )\s*(\d+)\s*(か月|週間|日間|年間|年|日|周|天|days?|weeks?|months?|years?)", lambda k: (found.append(f"now{today}"), f" {k[1]}{k[2]} ")[1], text)
    for pattern, value in table:
        text = re.sub(pattern, put(value), text)
    # a weekday is the one of this week; a month without a year is the one nearest to the question
    if re.search(r"[月火水木金土日]曜|(?:周|星期)[一二三四五六日天]|\b(?:mon|tues|wednes|thurs|fri|satur|sun)day\b", text) and not re.search(r"毎週|每周|every|毎", text):
        found.append(f"w{monday}")
    names = "january february march april may june july august september october november december".split()
    text = re.sub(r"\b(" + "|".join(n if n != "may" else r"may(?= \d|\s*(?:20|invoice|sales|report|\?|$))" for n in names) + r"|jan|feb|mar|apr|jun|jul|aug|sept?|oct|nov|dec)\b\.?", lambda k: f" {[n[:3] for n in names].index(k[1][:3]) + 1}月 ", text)
    text = re.sub(r"(?<!\d)(\d{2})年(?=度?\d{1,2}月|度|の?(?:売|q))", r"20\1年", text)
    text = re.sub(r"令和(\d+|元)年", lambda k: f"{2018 + (1 if k[1] == '元' else int(k[1]))}年", text)
    text = re.sub(r"(?<!\d)(20\d{2})[/-](\d{1,2})(?:[/-](\d{1,2}))?(?!\d)", lambda k: f"{k[1]}年{int(k[2])}月" + (f"{int(k[3])}日" if k[3] else ""), text)
    text = re.sub(r"(?<![\d/])(\d{1,2})/(\d{1,2})(?![\d/])", lambda k: f"{int(k[1])}月{int(k[2])}日" if 1 <= int(k[1]) <= 12 and 1 <= int(k[2]) <= 31 else k[0], text)
    months = [int(k) for k in re.findall(r"(?<![\dか])(\d{1,2})月", text)]
    if months and not re.search(r"\d{4}|毎年|每年|every year", text) and not found:
        found.append(f"y{y if months[0] <= m + 6 else y - 1}")
    return sorted(set(found)), text


# ---------------------------------------------------------------- taking a question apart
def _load() -> dict[str, str]:
    """word -> the word that stands for its group. The groups written for this program come first."""
    out: dict[str, str] = {}
    for g in json.loads((HERE / "words/sudachi_ja.json").read_text(encoding="utf-8")):
        if not any(w in wording.JA_WORDS or w in wording.JA_APART for w in g):
            for w in g:
                out.setdefault(w, g[0])
    return out


_tokenizer, _same_words = None, {}


def _tokens(text: str):
    global _tokenizer, _same_words
    with _lock:         # the tokenizer keeps a buffer: one question at a time
        if _tokenizer is None:
            from sudachipy import Dictionary
            d = Dictionary(dict="core")
            _tokenizer = d.tokenizer() if hasattr(d, "tokenizer") else d.create()
            _same_words = _load()
        from sudachipy import SplitMode
        return [(m.surface(), m.normalized_form().lower(), m.part_of_speech()) for m in _tokenizer.tokenize(text, SplitMode.A)]


def _phrases(text: str, table) -> tuple[str, set[str]]:
    kinds: set[str] = set()
    for pattern, kind, put in table:
        if kind and (m := pattern.search(text)):
            kinds.add(kind(m) if callable(kind) else kind)
        text = pattern.sub(put, text)
    if kinds & {"how"}:
        kinds.discard("want")
    for strong in ("diff", "why", "many", "howmuch", "howlong", "howoften", "until", "how"):
        if any(k.split(":")[0] == strong for k in kinds):
            kinds -= {"what", "yesno"} | ({"how"} if strong == "diff" else {"who"} if strong == "many" else set())
    if kinds - {"must", "can", "yesno", "want"}:          # 「何日前までに申請する必要がありますか」 asks how many days, not whether
        kinds -= {"must", "can", "yesno", "want"}
    elif len(kinds) > 1 and "want" in kinds:
        kinds.discard("want")
    if kinds & {"must", "can"}:
        kinds.discard("yesno")
    return text, kinds


def _words_ja(text: str) -> tuple[list[str], dict[str, str], int, list]:
    words, roles, neg, runs, run = [], {}, 0, [], []
    tokens = [t for t in _tokens(text) if t[0].strip()]
    i = 0
    while i < len(tokens):
        surface, norm, pos = tokens[i]
        if pos[0] in ("助動詞", "形容詞", "接頭辞") and norm in ("ない", "無い", "ず", "ぬ", "まい", "不", "非", "未", "無") or norm in ("以外", "除く", "抜き", "無し", "なし", "禁止"):
            neg += 1
            words.append("not") if norm in ("以外", "除く") else None
        elif pos[0] == "接頭辞" and norm in ("御", "お", "ご"):
            pass
        elif pos[0] in ("名詞", "動詞", "形容詞", "形状詞", "副詞", "接頭辞", "接尾辞", "代名詞", "連体詞", "感動詞", "接続詞") and norm not in wording.JA_STOP:
            word = wording.JA_WORDS.get(norm, norm)
            if word:
                words.append(word)
        elif pos[0] == "助動詞" and norm in ("れる", "られる", "せる", "させる") and words:          # 「断る」 and 「断られる」
            roles["voice:" + words[-1]] = norm
        elif pos[0] == "助詞":
            if norm in ("だけ", "のみ", "しか", "ばかり"):
                words.append("only")
                neg -= norm == "しか"          # しか…ない says only, not no
            elif norm in ("から", "まで", "より", "へ", "に", "を", "が", "と") and pos[1] == "格助詞" and words:
                roles.setdefault("".join(r[1] for r in run) or words[-1], {"へ": "に"}.get(norm, norm))
        # neighbouring nouns, as they stand there: 「出張手当」 is one entry of the dictionary, but two words here
        if pos[0] in ("名詞", "接頭辞", "接尾辞", "形状詞"):
            run.append((surface.lower(), wording.JA_WORDS.get(norm, norm)))
        if run and (pos[0] not in ("名詞", "接頭辞", "接尾辞", "形状詞") or i == len(tokens) - 1):
            for x in range(len(run)):
                for y in range(x + 1, min(len(run), x + 5) + 1):
                    g = _same_words.get("".join(r[0] for r in run[x:y]))
                    if g:
                        runs.append((g, frozenset(r[1] for r in run[x:y])))
            run = []
        i += 1
    return words, roles, neg, runs


def _stem(w: str) -> str:
    for end, put in (("ies", "y"), ("sses", "ss"), ("ing", ""), ("ed", ""), ("es", ""), ("s", "")):
        if w.endswith(end) and len(w) - len(end) >= 3 and not w.endswith(("ss", "us", "is")):
            w = w[:-len(end)] + put
            break
    if len(w) > 3 and w[-1] == w[-2] and w[-1] not in "sle":
        w = w[:-1]
    return w[:-1] if len(w) > 4 and w.endswith("e") else w


def _words_en(text: str, exact: frozenset = frozenset()) -> tuple[list[str], dict[str, str], int]:
    words, roles, neg, before = [], {}, 0, ""
    for w in re.findall(r"[a-z][a-z0-9+#&-]*|[^\x00-\x7f]+", text.replace("'s", "")):
        if w in ("not", "no", "never", "without", "except", "cannot", "neither", "nor", "none", "unless"):
            neg += 1
        elif w not in wording.EN_STOP:
            s = w if w in exact else wording.EN_WORDS.get(w) or wording.EN_WORDS.get(_stem(w)) or _stem(w)
            words.append(s)
            if before in ("from", "to", "before", "after", "until", "by", "for", "under", "over", "than", "into"):
                roles.setdefault(s, {"into": "to"}.get(before, before))
        if w in ("before", "after", "until", "since", "than", "only", "outside", "within"):
            words.append(w)
        before = w if w in ("from", "to", "before", "after", "until", "by", "for", "under", "over", "than", "into") else before if w in ("a", "an", "the", "my", "our", "your") else ""
    return words, roles, neg


def _words_zh(text: str) -> tuple[list[str], dict[str, str], int]:
    """Without a dictionary of words: whatever is left when the forms of asking and the small words are gone has to be the same."""
    neg = len(re.findall(r"不|没|無|无|未|非(?!常)|别(?=[一-龥])|禁止", re.sub(r"[区分特级类个]别|不同|不[仅但]", "", text)))
    roles = {}
    for m in re.finditer(r"(从|到|给|向|比|被|由|对)([一-龥a-z]{1,2})", text):
        roles[m[2]] = m[1]
    words = []
    for run in re.findall(r"[a-z][a-z0-9+#.-]*|[一-龥]+|[ぁ-んァ-ヶー]+", text):
        words += [run] if run[0] < "\u3000" else [c for c in run if c not in wording.ZH_STOP]
    return words, roles, neg


@lru_cache(maxsize=4096)
def read(question: str, lang: str, today: date, fiscal: int = 4) -> dict:
    text = normal(question)
    quotes = []
    for m in _QUOTE.finditer(text):
        inner = next(g for g in m.groups() if g)
        quotes.append(normal(inner))          # what stands in quotation marks is the thing itself: 「弊社」 is not 「小社」
        text = text.replace(m.group(), " ｑ " if len(inner) > 8 or re.search(r"[はがをにのです]", inner) and len(inner) > 4 else inner)
    whole = normal(question)
    text = numbers_plain(text)
    when, text = times(text, today, fiscal)
    if lang == "en":
        text = re.sub(r"\b(a|the|my|his|her) will\b", r"\1 testament", text)
        text = re.sub(r"can't|cannot", "can not", text).replace("won't", "will not").replace("n't", " not")
        for word, digit in zip("two three four five six seven eight nine ten".split(), range(2, 11)):
            text = re.sub(rf"\b{word}\b", str(digit), text)
    if lang == "ja":
        for pattern, put in wording.JA_SAME:
            text = pattern.sub(put, text)
    if lang == "zh":
        for pattern, put in wording.ZH_SAME:
            text = pattern.sub(put, text)
    text, kinds = _phrases(text, {"ja": wording.JA_ASK, "zh": wording.ZH_ASK, "en": wording.EN_ASK}[lang])
    numbers, beside, marks = [], [], []
    plain = text

    def number(m):
        before, after = re.search(r"([一-龥々ァ-ヶーa-z]+)[^一-龥々ァ-ヶーa-z]{0,2}$", plain[:m.start()]), re.match(r"[^一-龥々ァ-ヶーa-z]{0,1}([一-龥々ァ-ヶーa-z]+)", plain[m.end():])
        value = f"{float(m[1]):g}" if "." in m[1] else str(int(m[1])) if len(m[1]) < 16 else m[1]
        unit = re.sub(r"(?<=.)間$", "", (m[2] or "").strip())
        unit = {"名": "人", "才": "歳", "号": "日" if lang == "zh" and "月" in text[:m.start()][-3:] else "号", "个": "", "month": "か月", "months": "か月", "天": "日", "days": "日", "day": "日", "years": "年", "year": "年", "people": "人", "persons": "人", "yen": "円", "日元": "円", "¥": "円", "周": "週", "weeks": "週", "week": "週", "hours": "時間", "hour": "時間", "minutes": "分", "h": "時間", "つ": "個"}.get(unit, unit)
        numbers.append(value + unit)
        # 「80人に増えた」 and 「80人増えた」, "by 80" and "to 80", 增加到80 and 增加了80
        if lang == "ja":
            mark = re.match(r"(に(?=[増減上下な変])|まで|から|以上|以下|未満|超|より|前|後)", plain[m.end():])
        elif lang == "zh":
            mark = re.search(r"(到|至|了|超过|多于|少于|满|约)$", plain[:m.start()].rstrip())
        else:
            mark = re.search(r"\b(to|by|from|over|under|above|below|until|before|after|at least|at most|more than|less than)\s*[$€£¥]?$", plain[:m.start()])
        if mark:
            marks.append(value + unit + {"至": "到"}.get(mark[1], mark[1]))
        beside.append((value + unit, before[1][-4:] if before else "", after[1][:4] if after else ""))
        return " "
    units = r"か月|months?|weeks?|days?|years?|hours?|minutes?|people|persons|yen|日元|h(?![a-z])|" + _COUNTERS
    text = re.sub(rf"(?<![a-z.\d])(\d+(?:\.\d+)?)\s*({units})?", number, text)
    if lang == "ja" and not kinds and re.search(r"[るうくすつむぐぶ](?:の)?[?？]\s*$", question):          # 「出席する?」
        kinds.add("yesno")
    words, roles, neg, *runs = {"ja": _words_ja, "zh": _words_zh, "en": lambda x: _words_en(x, frozenset(k.lower() for k in re.findall(r"\b[A-Z][A-Z0-9]+\b", question)))}[lang](text)
    return {"lang": lang, "numbers": sorted(numbers), "order": numbers, "times": when, "quotes": quotes, "whole": whole, "marks": marks, "negation": neg % 2 if lang != "zh" else neg, "kinds": kinds, "words": words, "roles": roles, "runs": runs[0] if runs else [], "beside": beside, "text": plain}


# ---------------------------------------------------------------- comparing
_OPEN = {"howmuch", "what", "who", "many"}          # 「日当を教えて」 and 「日当はいくら」


def _moved(a: dict, b: dict) -> bool:
    """The same number, but beside another word that is in both questions: 「売価1000円の原価」 and 「原価1000円の売価」."""
    for n, before, after in a["beside"]:
        others = [x for x in b["beside"] if x[0] == n]
        if others and all(any(mine and theirs and mine != theirs and mine[-2:] in b["text"] and theirs[-2:] in a["text"] for mine, theirs in ((before, x[1]), (after, x[2]))) for x in others):
            return True
    return False


def _kinds_agree(a: set[str], b: set[str]) -> bool:
    a, b = ({k.split(":")[0] if k in ("many:円", "many:元") else k for k in x} for x in (a, b))
    a, b = ({"howmuch" if k == "many" else k for k in x} for x in (a, b))
    if a == b:
        return True
    for x, y in ((a, b), (b, a)):
        if not x and all(k in _OPEN for k in y) or x == {"want"} and y in ({"how"}, set()) or not x and y == {"want"}:
            return True
    return False


def compare(a: dict, b: dict) -> dict:
    """{"same", "hard": [what forbids it], "words": [only in a, only in b]}"""
    hard, soft = [], []
    if a["lang"] != b["lang"]:
        hard.append("language")
    if a["times"] != b["times"]:
        hard.append("time")
    if a["numbers"] != b["numbers"]:
        hard.append("number")
    elif a["order"] != b["order"] and len(set(a["order"])) > 1:
        hard.append("direction")
    elif sorted(a["marks"]) != sorted(b["marks"]):
        soft.append("number")
    elif _moved(a, b):
        hard.append("direction")
    if any(q not in b["whole"] for q in a["quotes"]) or any(q not in a["whole"] for q in b["quotes"]):
        hard.append("quote")
    if a["negation"] != b["negation"]:
        hard.append("negation")
    manner = {"can", "must", "yesno", "want"}
    if not _kinds_agree(a["kinds"], b["kinds"]):          # 「乗れますか」 and 「乗ることは可能ですか」: perhaps the same, so a person may be asked
        figure = {"what", "howmuch"}          # with a period or a number, 「何」 can only ask for the amount
        if a["kinds"] | b["kinds"] <= figure:
            if not (a["times"] or a["numbers"]):
                soft.append("kind")
        else:
            (soft if a["kinds"] | b["kinds"] <= {"who", "whom"} or a["kinds"] <= manner and b["kinds"] <= manner else hard).append("kind")
    sa, sb = set(a["words"]), set(b["words"])
    voices = [{k for k in x["roles"] if k.startswith("voice:")} for x in (a, b)]
    if voices[0] != voices[1]:
        soft.append("direction")
    if (a["lang"] != "ja" or a["negation"] or b["negation"] or "ない" in a["whole"] or "なく" in a["whole"]) and sa == sb and a["words"] != b["words"] and "diff" not in a["kinds"]:
        soft.append("order")          # without particles, only the order tells who does what to whom
    firm = {"から", "まで", "より", "に", "が", "を", "と"} if a["lang"] == "ja" else None
    for w in set(a["roles"]) & set(b["roles"]):
        x, y = a["roles"][w], b["roles"][w]
        if x != y and (firm is None or x in firm and y in firm):
            hard.append("direction")
            break
    only = [[w for w in dict.fromkeys(a["words"]) if w not in sb], [w for w in dict.fromkeys(b["words"]) if w not in sa]]
    if only[0] or only[1]:          # 「宿泊料」 and 「宿泊費」: does the dictionary of synonyms explain the difference?
        for ga, wa in a["runs"]:
            for gb, wb in b["runs"]:
                if ga == gb and wa != wb and (wa & set(only[0]) or wb & set(only[1])):
                    only = [[w for w in only[0] if w not in wa], [w for w in only[1] if w not in wb]]
    return {"same": not hard and not soft and not only[0] and not only[1] and bool(sa or a["quotes"] or a["numbers"]), "hard": hard, "soft": soft, "words": only}
