"""What can be read off a Japanese or Chinese request by rules: which files, how old, which rows. The English half is ``mend_en``."""
from __future__ import annotations

import re

Q = "[「」『』“”\"' ]*"
QUOTED = r"[「『“\"]([^」』”\"\n]{1,200})[」』”\"]"
KINDS = (("pdf", r"pdf"), ("xlsx", r"excel|エクセル|xlsx?|表格文件"), ("csv", r"csv"), ("docx", r"word|ワード|docx?"), ("jpg", r"jpe?g"), ("png", r"png"), ("txt", r"txt|テキスト|文本文件"), ("zip", r"zip"), ("log", r"log(?!s)"), ("tmp", r"tmp"), ("mp4", r"mp4"), ("psd", r"psd"), ("dwg", r"dwg"), ("eml", r"eml"), ("pptx", r"pptx?|パワポ"), *((e, e) for e in ("tif", "heic", "dxf", "gpx", "mp3", "wav", "mov", "svg", "gif", "xml", "json", "bak")))
TOP = re.compile(r"(?i)一番上|最上|いちばん上|トップ|直下|この階層|同じ階層|同じ場所|最外层|最上层|根目录|这一层|同一层")
_NUMBERS = {c: n for n, c in enumerate("〇一二三四五六七八九十")} | {"两": 2}


def amount(text: str) -> str:
    """1,200 -> 1200, 10万 -> 100000, 三 -> 3"""
    text = text.replace(",", "").strip()
    if text in _NUMBERS:
        return str(_NUMBERS[text])
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(万|千|億|亿)?", text)
    if not m:
        return text
    n = float(m[1]) * {"万": 10 ** 4, "千": 1000, "億": 10 ** 8, "亿": 10 ** 8, None: 1}[m[2]]
    return str(int(n)) if n == int(n) else str(n)


def names_in(quote: str) -> str:
    """「運行日報」で始まるExcel -> 運行日報*.xlsx"""
    quote = re.sub(r"(?i)(?:→|->|⇒).*|[^\s、。]*zip\s*(?:に|へ|として|で|にした|file|包|文件)", "", quote)          # what it becomes is not what it is made from
    ends = [e for e, p in KINDS if re.search(rf"(?i)(?<![A-Za-z0-9])\.?(?:{p})(?![A-Za-z0-9])", re.sub(r"\S+\.(?:xlsx|csv|zip|txt|pdf)(?![A-Za-z])", "", quote))]
    m = re.search(rf"{QUOTED}\s*で始まる|{QUOTED}\s*から始まる|以?{QUOTED}\s*开头", quote)
    n = None if m else re.search(rf"{QUOTED}\s*(?:が|を)?(?:入って|含む|含ま|付い)|(?:包含|带有?|含有?){QUOTED}", quote)
    stem = f"{next(x for x in m.groups() if x)}*" if m else f"*{next(x for x in n.groups() if x)}*" if n else "*"
    return ";".join(f"{stem}.{e}" for e in ends) or (stem if stem != "*" else "")


def new_name(text: str) -> str:
    """「Scan_日付_番号」にそろえて: the words of the person, if they speak of a date or a number."""
    m = re.search(r"[「『“\"]([^「」『』“”\"/\n]*(?:日付|番号|連番|日期|编号|序号)[^「」『』“”\"/\n]*)[」』”\"]", text)
    return m[1] if m and not re.search(r"\.(?:xlsx|csv|txt|eml|zip)$", m[1]) else ""


def age_in(text: str) -> tuple[str, int, str] | None:
    """90日より古い / 最近两周"""
    unit = lambda u: "day" if re.match(r"日|天", u) else "week" if re.match(r"週|周|星期|个?星期", u) else "year" if u == "年" else "month"          # noqa: E731
    u = r"(日|週間|か月|ヶ月|ヵ月|カ月|ケ月|月|年|天|周|个?星期|个月)"
    m = re.search(rf"(\d+)\s*{u}\s*(?:間|以上)?\s*(?:より(?:も)?(?:前|古|昔)|以上前|以上(?:経|た|更新)|を?(?:過ぎ|超え|経過|経っ)|前より|没|未|前的|以前的|之前的)|(?:超过|早于|多于)\s*(?:了)?\s*(\d+)\s*{u}(?!.{{0,6}}以内)", text)
    if m:
        g = [x for x in m.groups() if x]
        return "older", int(g[0]), unit(g[1])
    m = re.search(rf"(\d+)\s*{u}\s*(?:以内|のうち|分以内|内)|(?:最近|近|这|過去|直近|ここ|この)\s*(\d+)\s*{u}", text)
    if m:
        g = [x for x in m.groups() if x]
        return "newer", int(g[0]), unit(g[1])
    m = re.search(r"半年(?:より|以上|前)|半年(?:以前|前)", text)
    return ("older", 6, "month") if m else None


def source_in(quote: str, folders: list[str]) -> str | None:
    """The folder that something is taken from: not the one it goes to."""
    if TOP.search(quote):
        return ""
    for f in sorted(folders, key=len, reverse=True):
        base = re.escape(f.rsplit("/", 1)[-1])
        if re.search(rf"(?i){base}{Q}(?:フォルダー?|文件夹|folder)?{Q}(?:の|内|中|にある|に入|直下|里)", quote):
            return f
    return None


_LESS, _MORE = r"少な|小さ|下回|未満|低い|安い|低于|少于|小于|不足|不到", r"多い|多く|大き|上回|超え|超の|高い|高于|大于|多于|超过"
_DATE = r"\d{4}\s*[-/.年]\s*\d{1,2}\s*[-/.月]\s*\d{1,2}\s*日?"
_N = r"\d[\d,]*(?:\.\d+)?\s*(?:万|千|億|亿)?"
_UNIT = r"(?:円|元|日元|人|名|件|個|个|点|枚|本|台|行|条|回|次|時間|小时|分|日|天|kg|%)?"
_BUT = re.compile(r"除了|不要|去掉|排除|不算")
_BUT_AFTER = re.compile(r"(?i)^[^、。，,\n]{0,14}(?:以外|除い|除く|除外|省い|外し|は?(?:いら|要ら)ない|不要|去掉)")
_TURN = {"<": ">=", ">": "<=", ">=": "<", "<=": ">"}


def _plain_date(text: str) -> str:
    y, m, d = re.findall(r"\d+", text)
    return f"{y}-{int(m):02d}-{int(d):02d}"


def conditions(text: str, heads: list[str]) -> list[dict]:
    """Every condition on rows that can be read off the request: with a heading of the table, and a value, a date or another heading."""
    if not heads:
        return []
    one, back, out = "|".join(map(re.escape, heads)), {h.casefold(): h for h in heads}, []

    def add(m: re.Match, column: str, op: str, value: str) -> None:
        column, other = back[column.casefold()], back.get(value.strip().casefold())
        if other == column or any(o["column"] == column and o["at"] <= m.start() < o["end"] for o in out):
            return
        if re.match(r"[^、。，,\n]{0,8}(?:なら(?!な)|たら|場合|时[，,]|的话)", text[m.end():]):          # a question for a fork, not for rows
            return
        if op in _TURN and re.match(r"[^、。，,\n]{0,8}(?:除い|除く|除外|外し|省い|去掉|排除|删掉)", text[m.end():]):          # drop these: the others stay
            op = _TURN[op]
        if op == "=" and (_BUT.search(text[max(0, m.start() - 28):m.start()].rsplit("\n", 1)[-1].rsplit("。", 1)[-1]) or _BUT_AFTER.search(text[m.end():])):
            op = "!="
        value = f"[{other}]" if other else _plain_date(value) if re.fullmatch(_DATE, value.strip()) else amount(value) if re.fullmatch(_N, value.strip()) else value.strip()
        out.append({"q": m[0].strip(" 、,"), "do": "keep", "column": column, "op": op, "value": value, "at": m.start(), "end": m.end()})
    v = rf"({one}|{_DATE}|{_N})"
    for m in re.finditer(rf"(?i)({one}){Q}\s*(?:が|は|在|从|是)?\s*({_DATE}|{_N})\s*{_UNIT}\s*(?:から|〜|～|~|到|至|と|-)\s*({_DATE}|{_N})\s*{_UNIT}\s*(?:まで|の間|之间|以内|間)?", text):
        if re.search(r"まで|間|之间|到|至|〜|～|~", m[0]) and bool(re.fullmatch(_DATE, m[2].strip())) == bool(re.fullmatch(_DATE, m[3].strip())):
            low, high = ({"q": m[0].strip(), "do": "keep", "column": back[m[1].casefold()], "op": op, "value": _plain_date(x) if re.fullmatch(_DATE, x.strip()) else amount(x), "at": m.start(), "end": m.end(), "pair": True} for op, x in ((">=", m[2]), ("<=", m[3])))
            out += [low, high]
    for m in re.finditer(rf"(?i)({one}){Q}(?:の数)?(?:が|は|を)?\s*{Q}{v}{Q}{_UNIT}\s*(?:(以上|及以上|以降|以後|或以上)|(以下|及以下|以前|及以前)|(?:より(?:も)?|を)?\s*(?:({_LESS}|之前|より前|に(?:届|達し|満た)[^、。]{{0,4}}(?:ない|ず))|({_MORE}|之后|より後|超(?=の|え|過))))", text):
        add(m, m[1], ">=" if m[3] else "<=" if m[4] else "<" if m[5] else ">", m[2])
    for m in re.finditer(rf"(?i)({one}){Q}\s*(?:在|是)?\s*(?:(大于等于|不少于|不低于|至少)|(小于等于|不超过|不高于|至多)|({_LESS})|({_MORE}))\s*{Q}{v}", text):
        add(m, m[1], ">=" if m[2] else "<=" if m[3] else "<" if m[4] else ">", m[6])
    for m in re.finditer(rf"(?i)({one}){Q}\s*(?:が|は|的?是|为)?\s*(?:空欄|空白|空の|空に|空っぽ|空(?=で|だ|と|、|$)|未入力|未記入|入っていない|書かれていない|为空|空的|空着|没填)", text):
        add(m, m[1], "empty", "")
    for m in re.finditer(rf"(?i)({one}){Q}\s*(?:が|は|の)\s*(\d{{4}})年(\d{{1,2}})月(?!\s*\d)|({one}){Q}\s*(?:在|是|为)\s*(\d{{4}})年(\d{{1,2}})月(?!\s*\d)", text):
        g = [x for x in m.groups() if x]
        add(m, g[0], "month", f"{g[1]}-{int(g[2]):02d}")
    for m in re.finditer(rf"(?i)({one}){Q}\s*(?:が|は|还?是|为|等于|=)\s*{QUOTED}", text):
        add(m, m[1], "=", m[2])
    for m in re.finditer(rf"(?i)({one}){Q}\s*(?:が|は)\s*({_DATE}|[^\s、。「」がはをのに]{{1,20}})\s*の(?=行|もの|もん|人|やつ|ヤツ|分|方|商品|データ|とこ|だけ|件|日|お客|案件)", text):
        add(m, m[1], "=", m[2])
    return sorted(out, key=lambda c: c["at"])
