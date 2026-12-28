"""Sets the list of steps of a small language model right, by reading the request once more with rules.

Every rule stands for a mistake that a real model made again and again: a line with totals that nobody wanted, "add up" taken for "count",
the second of two conditions left out, the question asked after the answer, a quoted sentence written in other words. The rules only use what
is written in the request and what exists in the folder; where they find nothing, the draft stays as the model wrote it.
"""
from __future__ import annotations

import re
import unicodedata

from . import flow as flows

Q = "[「」『』“”\"' ]*"
QUOTED = r"[「『“\"]([^」』”\"\n]{1,200})[」』”\"]"
CLAUSE = r"[、。，,;；\n]"
LEAVE = re.compile(r"(?i)残し|残す|残る|そのまま|触ら|触れ|触る|いじら|動かさ|消さない|対象外|いらない|不要|保留|留着|不要动|不动|别动|别删|不用|leave|keep the original|untouched|\bstay|don't touch|do not touch|not needed|no need")
TELL = re.compile(r"(?i)知らせ|教え|通知|連絡|伝え|書い|書き|書く|メモ|報告|告诉|提醒|写(?![真しする])|tell|notify|let me know|note|write|say")
APART = re.compile(r"(?i)分け|別々|別の\s*(?:ファイル|Excel|エクセル|CSV)|ごとに\s*(?:1つ|一つ|ファイル|Excel|エクセル|CSV)|ずつ|分成|拆|分别|分開|分开|单独|各自|separate|split|one (?:\w+ )?file|a file (?:for|per)|each (?:\w+ ){0,3}file|own file|individual")
MAIL = re.compile(r"(?i)メールの?下書き|下書きメール|メール文|邮件草稿|草拟|起草|draft (?:an? |the )?(?:e-?)?mail|(?:e-?)?mail draft")
AWAY = re.compile(r"(?i)消し|消す|消去|削除|捨て|ごみ箱|ゴミ箱|片づけ|片付け|処分|破棄|删|清理|扔|丢|回收站|delete|trash|remove|discard|throw|clear|get rid|\bbin\b")
NOT_AWAY = re.compile(r"(?i)消さ|消すな|削除(?:しない|せず|は不要)|捨てない|残|别删|不要删|不删|别扔|保留|don'?t (?:delete|remove|throw|bin)|do not (?:delete|remove)|never delete|without deleting")
ROWS = re.compile(r"(?i)だぶ|ダブ|重複|重なり|二重|行|重复|一样|duplicate|repeat|\brows?\b|\blines?\b")
DEDUPE = re.compile(r"(?i)重複|だぶ|ダブ|同じ|重なり|二重|一意|重复|相同|一样|一模|duplicate|repeat|unique|twice|same|identical|\bonce\b")
SORT = re.compile(r"(?i)順|並べ|並び|上位|下位|トップ|ベスト|ワースト|ランキング|番目|から\d+[件行人個]|が上|が先|を上に|排|顺序|前\d|前[一二三四五十]|最[多高大少低小新早]|从[高低大小多少新旧早长短]|sort|order|top|best|worst|highest|lowest|largest|smallest|most|least|rank|first|latest|newest|oldest|alphabet|descending|ascending|busiest")
TWICE = re.compile(r"(?i)[^、。，,.\n]*(?:重複|だぶ|ダブ|二重|まったく同じ行|全く同じ行|重复|一模一样|duplicate|repeated row|identical row)[^、。，,.\n]*")
COPY = re.compile(r"(?i)コピー|写し|写す|複製|控え|バックアップ|复制|拷贝|备份|copy|copies|back ?up|duplicate")
OUTSIDE = re.compile(r"(?i)(?:の外|以外の(?:場所|フォルダー?))[^。\n]{0,8}(?:関係|触|対象外|そのまま)|别动[^。]{0,8}外面|nothing outside|outside [^.\n]{0,24}alone")
KEPT = re.compile(r"(?i)(?:原本|元の(?:ファイル|もの)|元は)[^。\n]{0,24}(?:残|そのまま)|(?:原件|原文件)[^。\n]{0,12}(?:留|不动|保留)|(?:leave|keep) (?:the )?originals?")
MOVE = re.compile(r"(?i)移し|移す|移動|移っ|うつ|入れて|しまって|移到|移动|挪|放到|\bmov(?:e|ing)|\bput\b|\bfile (?:them|it)\b")
ADD_UP = re.compile(r"(?i)合計|総計|集計|合计|总计|总和|汇总|求和|\btotal|\bsum\b|\badd(?:ed|ing)? up")
AVERAGE = re.compile(r"(?i)平均|\baverage|\bmean\b")
COUNTING = re.compile(r"(?i)件数|行数|行の数|何件|何人|何回|数え|笔数|条数|次数|几[件条笔个]|多少[件条笔个]|\bcount|how many|number of")
TOTAL_ROW = re.compile(r"(?i)合計(?:の)?行|総計|総合計|(?:最後|一番下|末尾)に[^、。]{0,6}合計|全体の合計|合计行|总计行?|最后[^，。]{0,8}(?:合计|总计)|total (?:row|line)|grand total|overall total|total at the (?:bottom|end)")
NEVER_MIND = re.compile(r"(?i)なし(?:で|$|。)|は?(?:作ら|書か)ない|不要|不用写|不写|不用发|就不用|don'?t (?:write|make|create)|no (?:note|mail|file)")
MINE = re.compile(r"(?i)こっちで|こちらで|自分で|下書きだけ|我自己|i(?:'| wi)ll (?:send|do)|myself")
TABLES = re.compile(r"(?i)\.(?:csv|xlsx|xlsm|tsv|txt)\b|\*$|^[^.]*$")
KINDS = (("pdf", r"pdf"), ("xlsx", r"excel|エクセル|xlsx?|表格文件"), ("csv", r"csv"), ("docx", r"word|ワード|docx?"), ("jpg", r"jpe?g"), ("png", r"png"), ("txt", r"txt|テキスト|文本文件"), ("zip", r"zip"), ("log", r"log(?!s)"), ("tmp", r"tmp"), ("mp4", r"mp4"), ("psd", r"psd"), ("dwg", r"dwg"), ("eml", r"eml"), ("pptx", r"pptx?|パワポ"), *((e, e) for e in ("tif", "heic", "dxf", "gpx", "mp3", "wav", "mov", "svg", "gif", "xml", "json", "bak")))
TOP = re.compile(r"(?i)一番上|最上|いちばん上|トップ|直下|この階層|同じ階層|同じ場所|最外层|最上层|根目录|这一层|同一层|^(?:the )?(?:top|main|root|same)\b|top (?:folder|level)|top$")
_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10} | {c: n for n, c in enumerate("〇一二三四五六七八九十")} | {"两": 2}


def flat(text: str) -> str:
    return re.sub(r"[\s　、。，．,.!！?？「」『』（）()\"'“”‘’]+", "", unicodedata.normalize("NFKC", str(text))).casefold()


def amount(text: str) -> str:
    """10万 -> 100000, 1,200 -> 1200, three -> 3"""
    text = text.replace(",", "").strip().lower()
    if text in _NUMBERS:
        return str(_NUMBERS[text])
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(万|千|億|亿|k)?", text)
    if not m:
        return text
    n = float(m[1]) * {"万": 10 ** 4, "千": 1000, "k": 1000, "億": 10 ** 8, "亿": 10 ** 8, None: 1}[m[2]]
    return str(int(n)) if n == int(n) else str(n)


def place(quote: str, text: str) -> int:
    """Where in the request does this step begin? -1: nowhere."""
    at = text.find(quote) if quote else -1
    return at if at >= 0 or len(quote) < 8 else text.find(quote[:12])


def sentence(quote: str, text: str) -> str:
    """The whole sentence around a quote."""
    at = place(quote, text)
    if at < 0:
        return quote
    return re.split(r"[。\n]", text[:at])[-1] + quote + re.split(r"[。\n]", text[at + len(quote):])[0]


def heads_of(known: dict) -> list[str]:
    return sorted({h for hs in known["heads"].values() for h in hs if len(h) > 1}, key=len, reverse=True)


# ---------------------------------------------------------------- which files
def kinds_in(quote: str) -> str:
    """「運行日報」で始まるExcel -> 運行日報*.xlsx"""
    quote = re.sub(r"(?i)(?:→|->|⇒).*|[^\s、。]*zip\s*(?:に|へ|として|で|にした|file|包|文件)", "", quote)          # what it becomes is not what it is made from
    ends = [e for e, p in KINDS if re.search(rf"(?i)(?<![A-Za-z0-9])\.?(?:{p})(?![A-Za-z0-9])", re.sub(r"\S+\.(?:xlsx|csv|zip|txt|pdf)(?![A-Za-z])", "", quote))]
    m = re.search(rf"{QUOTED}\s*で始まる|{QUOTED}\s*から始まる|以?{QUOTED}\s*开头|(?:starting|beginning|starts?|begins?) with {QUOTED}", quote)
    n = None if m else re.search(rf"{QUOTED}\s*(?:が|を)?(?:入って|含む|含ま|付い)|(?:包含|带有?|含有?){QUOTED}|(?:containing|with) {QUOTED} in (?:the|its|their) name", quote)
    stem = f"{next(x for x in m.groups() if x)}*" if m else f"*{next(x for x in n.groups() if x)}*" if n else "*"
    return ";".join(f"{stem}.{e}" for e in ends) or (stem if stem != "*" else "")


def age_in(text: str) -> tuple[str, int, str] | None:
    unit = lambda u: "day" if re.match(r"日|天|day", u, re.I) else "week" if re.match(r"週|周|星期|week", u, re.I) else "year" if re.match(r"年|year", u, re.I) else "month"          # noqa: E731
    u = r"(日|週間|か月|ヶ月|ヵ月|カ月|ケ月|月|年|天|周|个?星期|个月|days?|weeks?|months?|years?)"
    m = re.search(rf"(?i)(\d+)\s*{u}\s*(?:間|以上)?\s*(?:より(?:も)?(?:前|古|昔)|以上前|以上(?:経|た|更新)|を?(?:過ぎ|超え|経過|経っ)|前より|没|未|前的|以前的|之前的)|(?:超过|早于|多于|older than|more than|over|untouched for|changed for|at least)\s*(?:了)?\s*(\d+)\s*{u}(?!.{{0,6}}以内)|(\d+)\s*{u} (?:old|ago) or (?:more|older)", text)
    if m:
        g = [x for x in m.groups() if x]
        return "older", int(g[0]), unit(g[1])
    m = re.search(rf"(?i)(\d+)\s*{u}\s*(?:以内|のうち|分以内|内)|(?:最近|近|这|過去|直近|ここ|この)\s*(\d+)\s*{u}|(?:last|past|within(?: the last)?|newer than)\s*(\d+)\s*{u}", text)
    if m:
        g = [x for x in m.groups() if x]
        return "newer", int(g[0]), unit(g[1])
    m = re.search(r"半年(?:より|以上|前)|半年(?:以前|前)", text)
    return ("older", 6, "month") if m else None


def source_in(quote: str, known: dict) -> str | None:
    """The folder that something is taken from: not the one it goes to."""
    if TOP.search(quote):
        return ""
    for f in sorted(known["folders"], key=len, reverse=True):
        base = re.escape(f.rsplit("/", 1)[-1])
        if re.search(rf"(?i){base}{Q}(?:フォルダー?|文件夹|folder)?{Q}(?:の|内|中|にある|に入|直下|里)|(?:\bin|from|inside|of)\s+(?:the\s+)?{Q}{base}(?![\w])", quote):
            return f
    return None


def _files(steps: list[dict], text: str, known: dict) -> list[dict]:
    """Every line of work with files begins with the choice of its files, also when the model has written only "PDFs -> Slips"."""
    out: list[dict] = []
    for s in [s for s in steps if s["do"] == "trash" and any(o["do"] == "zip" for o in steps) and re.search(r"(?i)zip|まとめ(?:た|終)|打包|pack", str(s.get("q") or ""))]:          # 「zipにした元のExcelはごみ箱」
        next(o for o in steps if o["do"] == "zip")["remove_originals"] = True
        steps.remove(s)
    waiting = [s for s in steps if s["do"] == "find"]
    used: list[int] = []
    for s in steps:
        if s["do"] == "find":
            if id(s) in used:
                continue
            used.append(id(s))
            out.append(s)
            continue
        if s["do"] in flows.NEEDS_FILES and s["do"] != "read":
            quote = str(s.get("q") or "")
            names, folder, before = kinds_in(quote), source_in(quote, known), next((o for o in reversed(out) if o["do"] == "find"), None)
            acted = before is not None and any(o["do"] in ("move", "copy", "rename", "trash", "zip") for o in out[out.index(before):])
            differs = names and before is not None and (folder is not None and folder != before.get("folder") or kinds_in(str(before.get("q") or "")) != names and not str(before.get("names") or "").endswith(names.rsplit(".", 1)[-1]))
            if before is None and (waiting and not names) or names and (before is None or acted and differs):
                later = next((f for f in waiting if id(f) not in used and (folder is None or f.get("folder") == folder)), None)
                if later:
                    used.append(id(later))
                    out.append(later)
                elif names:
                    out.append({"q": quote, "do": "find", "if": s.get("if", "always"), "folder": folder or "", "names": names, "subfolders": False, "age": "any", "age_n": 0})
        elif s["do"] == "read" and not any(o["do"] == "find" for o in out) and waiting:
            used.append(id(waiting[0]))
            out.append(waiting[0])
        out.append(s)
    for f in (o for o in out if o["do"] == "find"):
        quote = str(f.get("q") or "")
        after = next((o for o in out[out.index(f) + 1:out.index(f) + 2] if o["do"] in flows.NEEDS_FILES), {})
        if str(f.get("names") or "*") == "*":
            f["names"] = kinds_in(quote) or kinds_in(str(after.get("q") or "")) or "*"
        old = age_in(quote) or (age_in(text) if f.get("age") in ("older", "newer") or sum(o["do"] == "find" for o in out) == 1 else None)
        f["age"], f["age_n"], f["age_unit"] = old if old else ("any", 0, "day")          # 「2か月分」 is no age
        if re.search(r"サブフォルダー?(?:の中)?(?:は|に).{0,6}(?:触|いじ|見な|対象外)|直下|只看这一层|(?:not|without|ignore|skip) (?:the |any )?subfolders|(?:top level|this folder) only", text):
            f["subfolders"] = False
        elif re.search(r"(?i)(?:サブフォルダー?|下のフォルダー?|中のフォルダー?)(?:の中)?(?:も|まで|を?含)|(?:包括|连|包含)子文件夹|子文件夹(?:也|都|里也)|(?:including|with|and) (?:all |any |its |the )?subfolders|(?:including|and) (?:the )?(?:ones|files|those) in (?:the )?(?:sub)?folders inside", text):
            f["subfolders"] = True
    return _only(out, text)


def _only(steps: list[dict], text: str) -> list[dict]:
    """A choice of files that the request rules out, or that takes more kinds than the sentence about it names."""
    out = list(steps)
    for f in [s for s in steps if s["do"] == "find"]:
        others = [o for o in out if o["do"] == "find" and o is not f]
        i = next(j for j, o in enumerate(out) if o is f)
        act = out[i + 1] if i + 1 < len(out) else {}
        parts = [n for n in str(f.get("names") or "").split(";") if n]
        ends = [n.rsplit(".", 1)[-1] for n in parts if "." in n]
        if not f.get("folder") and OUTSIDE.search(text) and any(o.get("folder") and set(parts) <= set(str(o.get("names")).split(";")) for o in others):
            del out[i:next((j for j in range(i + 1, len(out)) if out[j]["do"] == "find"), len(out))]          # the same outside of the folder that was named
            continue
        ruled_out = ends and all(re.search(rf"(?i)(?<![A-Za-z0-9]){re.escape(e)}(?![A-Za-z0-9])(?:ファイル|文件|files?)?(?:は|も|就|)[^、。，,.\n]{{0,8}}(?:不要(?!な)|対象外|触ら|そのまま|消さない|不动|别动|不用|not needed|alone)", text) for e in ends)
        if others and (ruled_out or act.get("do") == "read" and not any(TABLES.search(n) for n in parts) and any(TABLES.search(str(o.get("names"))) for o in others)):
            del out[i]          # what stands behind it belongs to the choice before
            continue
        if len(ends) > 1 and act.get("do") in ("move", "copy", "trash", "zip", "rename"):
            goal = str(act.get("to") or "").rsplit("/", 1)[-1]
            said = next((c for c in re.split(r"[。\n]|\.\s", text) if goal and goal in c), "") or sentence(str(act.get("q") or ""), text)
            kinds = [e for e in ends if re.search(rf"(?i)(?<![A-Za-z0-9]){re.escape(e)}(?![A-Za-z0-9])", said)]
            if kinds and len(kinds) < len(ends):
                f["names"] = ";".join(n for n in parts if n.rsplit(".", 1)[-1] in kinds)
    return out


# ---------------------------------------------------------------- which rows
_LESS, _MORE = r"少な|小さ|下回|未満|低い|安い|低于|少于|小于|不足|不到|below|less than|under|lower than|fewer than|before|earlier than", r"多い|多く|大き|上回|超え|超の|高い|高于|大于|多于|超过|above|more than|over|greater than|higher than|exceeds|after|later than"
_DATE = r"\d{4}\s*[-/.年]\s*\d{1,2}\s*[-/.月]\s*\d{1,2}\s*日?"
_N = r"\d[\d,]*(?:\.\d+)?\s*(?:万|千|億|亿)?"
_UNIT = r"(?:円|元|日元|人|名|件|個|个|点|枚|本|台|行|条|回|次|時間|小时|分|日|天|kg|%|yen|hours?|people|pcs)?"
_BUT = re.compile(r"(?i)ignore|except|skip|without|exclud|leave out|apart from|drop|除了|不要|去掉|排除|不算")
_BUT_AFTER = re.compile(r"(?i)^[^、。，,\n]{0,14}(?:以外|除い|除く|除外|省い|外し|は?(?:いら|要ら)ない|不要|去掉)")
_NO_WORD = {"below", "less", "more", "over", "under", "at", "the", "a", "an", "empty", "blank", "not", "missing", "before", "after", "between", "in", "older", "greater", "higher", "lower", "fewer", "on", "of", "to", "as", "still", "than", "and", "or", "by", "with", "it", "from"}


_TURN = {"<": ">=", ">": "<=", ">=": "<", "<=": ">"}


def _plain_date(text: str) -> str:
    y, m, d = re.findall(r"\d+", text)
    return f"{y}-{int(m):02d}-{int(d):02d}"


def conditions(text: str, known: dict) -> list[dict]:
    """Every condition on rows that can be read off the request: with a heading of the table, and a value, a date or another heading."""
    heads = heads_of(known)
    if not heads:
        return []
    one, back, out = "|".join(map(re.escape, heads)), {h.casefold(): h for h in heads}, []

    def add(m: re.Match, column: str, op: str, value: str) -> None:
        column, other = back[column.casefold()], back.get(value.strip().casefold())
        if other == column or any(o["column"] == column and o["at"] <= m.start() < o["end"] for o in out):
            return
        if re.match(rf"[^、。，,\n]{{0,8}}(?:なら(?!な)|たら|場合|时[，,]|的话)", text[m.end():]):          # a question for a fork, not for rows
            return
        if op in _TURN and re.search(r"(?i)\b(?:drop|remove|delete|throw out|leave out|exclude|ignore|skip)\b[^.;\n]{0,40}$", text[max(0, m.start() - 48):m.start()]) or op in _TURN and re.match(r"[^、。，,\n]{0,8}(?:除い|除く|除外|外し|省い|去掉|排除|删掉)", text[m.end():]):          # "drop everything with a date earlier than": the others stay
            op = _TURN[op]
        if op == "=" and (_BUT.search(text[max(0, m.start() - 28):m.start()].rsplit("\n", 1)[-1].rsplit("。", 1)[-1]) or _BUT_AFTER.search(text[m.end():])):
            op = "!="
        value = f"[{other}]" if other else _plain_date(value) if re.fullmatch(_DATE, value.strip()) else amount(value) if re.fullmatch(_N, value.strip()) else value.strip()
        out.append({"q": m[0].strip(" 、,"), "do": "keep", "column": column, "op": op, "value": value, "at": m.start(), "end": m.end()})
    v = rf"({one}|{_DATE}|{_N})"
    for m in re.finditer(rf"(?i)({one}){Q}\s*(?:が|は|在|从|是|between|from)?\s*({_DATE}|{_N})\s*{_UNIT}\s*(?:から|〜|～|~|到|至|と|and|to|-)\s*({_DATE}|{_N})\s*{_UNIT}\s*(?:まで|の間|之间|以内|間)?", text):
        if re.search(r"まで|間|之间|到|至|between|from|〜|～|~", m[0]) and bool(re.fullmatch(_DATE, m[2].strip())) == bool(re.fullmatch(_DATE, m[3].strip())):
            low, high = ({"q": m[0].strip(), "do": "keep", "column": back[m[1].casefold()], "op": op, "value": _plain_date(x) if re.fullmatch(_DATE, x.strip()) else amount(x), "at": m.start(), "end": m.end(), "pair": True} for op, x in ((">=", m[2]), ("<=", m[3])))
            out += [low, high]
    for m in re.finditer(rf"(?i)({one}){Q}(?:の数)?(?:が|は|を)?\s*{Q}{v}{Q}{_UNIT}\s*(?:(以上|及以上|以降|以後|或以上|or more|or above|and up|or later)|(以下|及以下|以前|及以前|or less|or fewer|or below|or earlier)|(?:より(?:も)?|を)?\s*(?:({_LESS}|之前|より前|に(?:届|達し|満た)[^、。]{{0,4}}(?:ない|ず))|({_MORE}|之后|より後|超(?=の|え|過))))", text):
        add(m, m[1], ">=" if m[3] else "<=" if m[4] else "<" if m[5] else ">", m[2])
    for m in re.finditer(rf"(?i)({one}){Q}\s*(?:is |are |was |在|是)?\s*(?:(大于等于|不少于|不低于|至少|at least|no less than|from)|(小于等于|不超过|不高于|至多|at most|up to|no more than)|({_LESS})|({_MORE}))\s*(?:the )?{Q}{v}", text):
        add(m, m[1], ">=" if m[2] else "<=" if m[3] else "<" if m[4] else ">", m[6])
    for m in re.finditer(rf"(?i)(?:(at least|no fewer than)|(at most|up to|no more than)|(less than|fewer than|under|below)|(more than|over|above))\s+({_N})\s+({one})\b", text):
        add(m, m[6], ">=" if m[1] else "<=" if m[2] else "<" if m[3] else ">", m[5])
    for m in re.finditer(rf"(?i)({one}){Q}\s+(?:of|is|are|at|with)?\s*({_N})\s+(?:(or more|or above|and up|or higher|or later)|(?:or less|or fewer|or below|or lower|or earlier))", text):
        add(m, m[1], ">=" if m[3] else "<=", m[2])
    for m in re.finditer(rf"(?i)({one}){Q}\s*(?:が|は|的?是|为|is |are )?\s*(?:空欄|空白|空の|空に|空っぽ|空(?=で|だ|と|、|$)|未入力|未記入|入っていない|書かれていない|为空|空的|空着|没填|empty|blank|missing|not filled)", text):
        add(m, m[1], "empty", "")
    for m in re.finditer(rf"(?i)({one}){Q}\s*(?:が|は|の)\s*(\d{{4}})年(\d{{1,2}})月(?!\s*\d)|({one}){Q}\s*(?:在|是|为)\s*(\d{{4}})年(\d{{1,2}})月(?!\s*\d)", text):
        g = [x for x in m.groups() if x]
        add(m, g[0], "month", f"{g[1]}-{int(g[2]):02d}")
    for m in re.finditer(rf"(?i)({one}){Q}\s*(?:が|は|还?是|为|等于|=|is |are |says |marked )\s*{QUOTED}", text):
        add(m, m[1], "=", m[2])
    for m in re.finditer(rf"(?i)({one}){Q}\s*(?:が|は)\s*({_DATE}|[^\s、。「」がはをのに]{{1,20}})\s*の(?=行|もの|もん|人|やつ|ヤツ|分|方|商品|データ|とこ|だけ|件|日|お客|案件)", text):
        add(m, m[1], "=", m[2])
    for m in re.finditer(rf"(?i)\b({one})\s+({_DATE})", text):
        add(m, m[1], "=", m[2])
    for m in re.finditer(rf"\b({one})\s+(?:is|are|=|equals|says)\s+([A-Za-z][\w-]*)", text, re.I):
        if m[2].lower() not in _NO_WORD:
            add(m, m[1], "=", m[2])
    return sorted(out, key=lambda c: c["at"])


def _rows(steps: list[dict], text: str, known: dict) -> list[dict]:
    found = conditions(text, known)
    asked = [s for s in steps if s["do"] == "check" and s.get("what") == "total"]
    found = [c for c in found if not any(str(a.get("column")) == c["column"] for a in asked)]
    for column in {c["column"] for c in found if c.get("pair")}:          # from ... to ...: both ends as written
        steps = [s for s in steps if s["do"] != "keep" or s.get("column") != column]
    for c in found:
        mine = [s for s in steps if s["do"] == "keep" and {str(s.get("column")), str(s.get("value") or "").strip("[]")} & {c["column"]}]
        twice = [x for x in found if x["column"] == c["column"]]
        if mine and len(twice) == 1:
            mine[0] |= {k: c[k] for k in ("column", "op", "value")}          # what is written there counts, not what the model made of it
            for extra in mine[1:]:
                steps.remove(extra)
        elif not mine or c.get("pair"):
            at = next((i for i in reversed(range(len(steps))) if steps[i]["do"] in ("read", "dedupe", "keep")), next((i for i, s in enumerate(steps) if s["do"] == "find"), None))
            if at is not None and (steps[at]["do"] != "find" or any(s["do"] in flows.NEEDS_TABLE for s in steps) or re.search(r"(?i)\.(?:xlsx|csv)", text)):
                steps.insert(at + 1, {k: c[k] for k in ("q", "do", "column", "op", "value")} | {"if": "always"})
    blank = re.search(r"(?i)空|未入力|未記入|入っていない|没填|empty|blank|missing|filled", text)
    return [s for s in steps if s["do"] != "keep" or s.get("column") and (s.get("op") not in ("empty", "not_empty") or blank)]


# ---------------------------------------------------------------- sums, order, first few
def per(text: str, known: dict) -> dict | None:
    """「支店ごとに金額を合計」 with both headings in the table: a sum, even if the model has passed over it."""
    heads = heads_of(known)
    if not heads:
        return None
    one, back = "|".join(map(re.escape, heads)), {h.casefold(): h for h in heads}
    for part in re.split(r"[。；;\n]", text):
        by = re.search(rf"(?i)(?:按照?|每个?|各|\bper|\bby|\beach|\bevery){Q}({one})|({one}){Q}(?:ごと|毎に|別に|別の)", part)
        verb = ADD_UP.search(part) or AVERAGE.search(part)
        if by and verb:
            group = (by[1] or by[2]).casefold()
            near = [(abs(m.start() - verb.start()), m[0]) for m in re.finditer(rf"(?i){one}", part) if m[0].casefold() != group]
            if near and min(near)[0] <= 30:
                return {"q": part[min(by.start(), verb.start()):max(by.end(), verb.end())].strip(), "do": "sum", "by": [back[group]], "how": "avg" if AVERAGE.search(part) else "sum", "columns": [back[min(near)[1].casefold()]], "label": "", "total_row": False}
    return None


_BIG, _SMALL = r"多い|大きい|高い|新しい|長い|遅い", r"少ない|小さい|低い|安い|古い|短い|早い|若い"
DOWN = re.compile(rf"(?i)(?:{_BIG})[^、。\n]{{0,8}}(?:順|から|が上|が先|を上|を先)|降順|从[高多大长新](?:到|往|至)|[高多大新长]的?(?:排|放|在)[^，。]{{0,3}}前|(?:highest|largest|biggest|busiest|most|newest|latest|longest|best)[^.,;\n]{{0,24}}(?:first|to|at the top|on top)|descending|high to low")
UP = re.compile(rf"(?i)(?:{_SMALL})[^、。\n]{{0,8}}(?:順|から|が上|が先|を上|を先)|昇順|日付順|从[低少小短旧早](?:到|往|至)|[低少小旧早短]的?(?:排|放|在)[^，。]{{0,3}}前|(?:lowest|smallest|least|oldest|earliest|shortest|fewest)[^.,;\n]{{0,24}}(?:first|to|at the top|on top)|ascending|alphabetical|low to high")
FIRST = re.compile(r"(?i)(?:上から|上位|トップ|ベスト|先頭(?:から)?|最初の)\s*(\d+|[一二三四五六七八九十])|前\s*(\d+|[一二三四五六七八九十])\s*(?:名|个|條|条|行|件|位|种)|\b(?:first|top|best|leading)\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b")


def _sums(steps: list[dict], text: str, known: dict) -> list[dict]:
    asked, lone = per(text, known), []
    for s in [s for s in steps if s["do"] == "sum"]:
        quote = str(s.get("q") or "")
        if s.get("how") == "count" and s.get("columns") and (ADD_UP.search(quote) or ADD_UP.search(text) and not COUNTING.search(quote)):
            s["how"] = "sum"          # who counts lines names no column
        if s.get("how") == "count" and asked and not COUNTING.search(text):
            s |= {"how": asked["how"], "by": asked["by"], "columns": asked["columns"]}
        if s.get("how") in ("count", "sum") and AVERAGE.search(quote) and s.get("columns"):
            s["how"] = "avg"
        if s.get("total_row") and not TOTAL_ROW.search(text):
            s["total_row"] = False
        if s.get("how") == "count" and not s.get("by"):          # "how many are there" is {count} in the note
            lone.append(str(s.get("label") or ""))
            steps.remove(s)
    for s in steps if lone else ():
        if isinstance(s.get("text"), str):
            s["text"] = re.sub(r"\{sum:[^{}]*\}", "{count}", s["text"])
    at = next((i for i, s in enumerate(steps) if s["do"] in ("read", "keep", "dedupe")), None)
    if asked and at is not None and not any(s["do"] == "sum" for s in steps):
        spot = next((i for i, s in enumerate(steps) if i > at and s["do"] not in ("read", "keep", "dedupe")), len(steps))
        steps.insert(spot, asked | {"if": "always"})
    counted = re.search(rf"(?i)({'|'.join(map(re.escape, heads_of(known))) or 'x^'}){Q}(?:ごと|毎|別)[^。\n]{{0,16}}(?:件数|行の数|何件|何人|何冊|数え)|(?:按|每个?|各){Q}({'|'.join(map(re.escape, heads_of(known))) or 'x^'})[^。\n]{{0,16}}(?:件数|条数|笔数|次数|行数|多少|几)|(?:count|how many|number of)[^.\n]{{0,40}}(?:per|by|for each|each|every) {Q}({'|'.join(map(re.escape, heads_of(known))) or 'x^'})", text)
    if counted and at is not None and not any(s["do"] == "sum" for s in steps):
        head = next(g for g in counted.groups() if g)
        spot = next((i for i, s in enumerate(steps) if i > at and s["do"] not in ("read", "keep", "dedupe")), len(steps))
        steps.insert(spot, {"q": counted[0], "do": "sum", "if": "always", "by": [next(h for h in heads_of(known) if h.casefold() == head.casefold())], "how": "count", "columns": [], "label": "", "total_row": False})
    return steps


def _order(steps: list[dict], text: str, known: dict) -> list[dict]:
    down, up, first = DOWN.search(text), UP.search(text), FIRST.search(text)
    way = down or up if bool(down) != bool(up) else None
    n = int(amount(next(g for g in first.groups() if g))) if first else 0
    steps = [s for s in steps if not (s["do"] == "keep" and first and first[0] in str(s.get("q") or "") and not conditions(str(s.get("q") or ""), known))]          # "keep only the first three" is part of the sorting
    sorts = [s for s in steps if s["do"] == "sort"]
    total = next((s for s in steps if s["do"] == "sum"), None)
    result = (total.get("label") or (total.get("columns") or [""])[0]) if total else ""
    for s in sorts:
        if total and result and s.get("column") == total.get("label") and steps.index(s) < steps.index(total):          # sorted by a column that the sum has yet to make
            steps.remove(s)
            steps.insert(steps.index(total) + 1, s)
    if way and not sorts and any(s["do"] in ("save", *flows.NEEDS_TABLE) for s in steps):
        clause = text[max(0, way.start() - 24):way.end() + 12]
        column = result or next((h for h in heads_of(known) if h in clause), "") or next((str(s["column"]) for s in reversed(steps) if s["do"] == "keep" and s.get("op") in (">=", "<=", ">", "<")), "")
        if column:
            spot = steps.index(total) + 1 if total else next((i for i, s in enumerate(steps) if s["do"] in ("save", "check", "note", "mail")), len(steps))
            sorts = [{"q": way[0], "do": "sort", "if": "always", "column": column, "order": "large_first" if down else "small_first", "top": 0}]
            steps.insert(spot, sorts[0])
    for s in sorts:
        if way and len(sorts) == 1:
            s["order"] = "large_first" if down else "small_first"
        if n and len(sorts) == 1:
            s["top"] = n
        elif not first:
            s["top"] = 0
        if total and steps.index(s) > steps.index(total) and result and s.get("column") in (total.get("columns") or []):
            s["column"] = result
    return steps


# ---------------------------------------------------------------- the fork
_ENOUGH = re.compile(r"(?i)(\d+)\s*(?:つ|個|件|本|枚|名|人|行|冊|台|个|份|条|种|张|(?:\w+ )?files?|rows?|of (?:them|those))?\s*(?:以上|或以上|或更多|及以上|or more|or above)|(?:at least|达到|满|至少(?:有)?)\s*(\d+)|(1件でも|1つでも|1人でも|少しでも|if there (?:are|is) any|if any|如果有(?!\d)|有的话|(?:もし)?あれば)")


_FEW = re.compile(r"(?i)(\d+)\s*(?:つ|個|件|本|枚|名|人|行|冊|台|个|份|条|种|张|files?|rows?)?\s*(?:以下|未満|に(?:届か|満た)ない|or fewer|or less)|(?:不到|没到|不足|少于|fewer than|less than|under)\s*(\d+)")


def _two_ways(steps: list[dict], text: str, enough: re.Match, few: re.Match) -> list[dict]:
    """「6枚以下なら …。7枚以上あるときは …」: what stands behind each question is its answer."""
    check = next(s for s in steps if s["do"] == "check")
    first, second = sorted((enough, few), key=lambda m: m.start())
    end = next((m.start() for m in re.finditer(r"[。\n]", text) if m.start() > second.end()), len(text))
    up = check.get("op") != "<="
    mine = []
    for s in steps:
        at = place(str(s.get("q") or ""), text) + len(str(s.get("q") or "")) - 1
        if s["do"] in ("move", "copy", "zip", "trash", "note", "mail", "rename") and place(str(s.get("q") or ""), text) >= 0 and first.start() <= at < end:
            s["if"] = "yes" if ((second if at >= second.start() else first) is enough) == up else "no"
            mine.append(s)
    if mine and any(steps.index(s) < steps.index(check) for s in mine):
        steps.remove(check)
        steps.insert(min(steps.index(s) for s in mine), check)
    return steps


def _fork(steps: list[dict], text: str, known: dict) -> list[dict]:
    taken = [(c["at"], c["end"]) for c in conditions(text, known)]
    enough = next((m for m in _ENOUGH.finditer(text) if not any(a <= m.start() < b for a, b in taken)), None)
    check = next((s for s in steps if s["do"] == "check"), None)
    if check is None and enough and any(s.get("if") in ("yes", "no") for s in steps):
        first = next(i for i, s in enumerate(steps) if s.get("if") in ("yes", "no"))
        check = {"q": enough[0], "do": "check", "if": "always", "what": "rows" if any(s["do"] in ("read", *flows.NEEDS_TABLE) for s in steps[:first]) else "files", "column": "", "op": ">=", "n": int(enough[1] or enough[2] or 1)}
        steps.insert(first, check)
    few = next((m for m in _FEW.finditer(text) if enough and not any(a <= m.start() < b for a, b in taken)), None)
    if check is not None and few and check.get("what") != "total" and abs(int(few[1] or few[2]) - int(enough[1] or enough[2] or 0)) <= 1 and few.start() != enough.start():
        return _two_ways(steps, text, enough, few)
    if check is not None and enough:
        i, asked = steps.index(check), enough.start()
        early = [s for s in steps[:i] if s["do"] in ("move", "copy", "zip", "trash", "note", "mail") and place(str(s.get("q") or ""), text) >= asked - 24 and re.search(r"(?i)たら|れば|なら|場合|如果|达到|[，,：:]?就|\bif\b|\bwhen\b", text[max(0, asked - 24):place(str(s.get("q") or ""), text) + 24])]
        if early:          # the answer was written down before the question
            steps.remove(check)
            steps.insert(steps.index(early[0]), check)
            for s in early:
                s["if"] = "yes"
    return steps


def opposite(a: dict, b: dict) -> bool:
    try:
        return a.get("what") == b.get("what") and a.get("column") == b.get("column") and a.get("op") != b.get("op") and abs(float(a["n"]) - float(b["n"])) <= 1
    except (KeyError, TypeError, ValueError):
        return False


# ---------------------------------------------------------------- words, letter by letter
_BLANK = re.compile(r"[○〇◯●]+|(?<![A-Za-z])(?:N|XX?|n)(?![A-Za-z])|＿+|__+")


def _sentence(raw: str) -> str:
    return _BLANK.sub("{count}", raw)


def _wording(steps: list[dict], text: str) -> list[dict]:
    """What stands in quotation marks is written as it stands."""
    strings = [(m.start(), m[1]) for m in re.finditer(QUOTED, text) if len(m[1]) > 3 and not re.search(r"\.(?:txt|xlsx|csv|eml|zip|pdf)$", m[1])]
    gone: set[int] = set()
    for s in steps:
        if s["do"] == "note" and str(s.get("file") or "").endswith(".eml"):          # a notice in a mail file is a draft mail
            s.update(do="mail", to="", subject=str(s.get("text") or "")[:60], name=s.pop("file"), attach=False)
    talk = [s for s in steps if s["do"] in ("note", "mail")]
    for s in talk:
        mine, body = str(s.get("text") or ""), re.search(rf"(?i)(?:本文|正文|内容|body|text)[^「『“\"\n]{{0,14}}{QUOTED}", text) if s["do"] == "mail" else None
        if body:
            s["text"] = _sentence(body[1])
            continue
        if s["do"] == "mail":
            s["text"] = _letter(s, steps, text)
        quote, stem = str(s.get("q") or ""), re.sub(r"\.\w+$", "", str(s.get("file") or s.get("name") or ""))
        mine = str(s.get("text") or "")
        theirs = {flat(_sentence(str(o.get("text") or ""))) for o in talk if o is not s and o["do"] == "note"} if s["do"] == "mail" else set()          # what a notice says is no letter
        free = [x for x in strings if flat(_sentence(x[1])) not in theirs]
        own = [x for x in free if x[1] in quote and x[0] not in gone]
        if not own and stem and stem in text:
            after = [x for x in free if x[0] > text.find(stem) and x[0] not in gone and x[0] - text.find(stem) < 90]
            own = after[:1]
        exact = next((x for x in free if flat(_sentence(x[1])) in flat(mine) or flat(mine) in flat(_sentence(x[1])) and len(flat(mine)) > 5), None)
        pick = exact or (own[0] if own else None)
        if pick:
            gone.add(pick[0])
            if flat(_sentence(pick[1])) not in flat(mine) or not exact:
                s["text"] = _sentence(pick[1])
    return steps


def _letter(mail: dict, steps: list[dict], text: str) -> str:
    """A draft about rows shows the rows, says nothing about files on this PC, and does not repeat what belongs into the notice of the other way."""
    body = str(mail.get("text") or "")
    others = [flat(_sentence(o)) for s in steps if s["do"] == "note" and s is not mail for o in (str(s.get("text") or ""),) if len(flat(o)) > 3]
    if len(flat(body)) > 7 and flat(body) in flat(text) and flat(body) not in others:          # the words of the person: not one is changed
        return body
    parts = [p for p in re.split(r"(?<=[。！？\n])|(?<=[.!?]) ", body) if "{made}" not in p and not (flat(p) and any(flat(p) in o or o in flat(p) for o in others))]
    if len(parts) > 1 or any(s["do"] == "read" for s in steps[:steps.index(mail)]):          # the subject is not said twice
        parts = [p for p in parts if not flat(p) or flat(p) != flat(mail.get("subject") or "")]
    if any(s["do"] == "read" for s in steps[:steps.index(mail)]) and "{list}" not in "".join(parts):
        parts = [p for p in parts if "{table}" not in p or p.strip() == "{table}"]
        if not any("{table}" in p for p in parts):
            parts.append("\n\n{table}")
    joined = "".join(p if p[-1:] in "。！？\n" or p.startswith("\n") else p + " " for p in parts)
    return re.sub(r"\n{3,}", "\n\n", re.sub(r" +(?=\n|$)", "", joined)).strip()


# ---------------------------------------------------------------- names
def with_folder(name: str, text: str, have: list[str], folder_of) -> str:
    """「申告フォルダの中に 2025年分.zip」: the model gives the name, the text says where."""
    known = name.split("{")[0]
    if "/" in name or len(known) < 2:
        return name
    m = re.search(rf"([^\s「」『』“”\"'、。，,をにへはもが]{{1,40}}){Q}(?:フォルダー?|文件夹|資料夾)(?:の中|の下|里面|里|内|中|下)?(?:に|へ|，|,|、)?{Q}{re.escape(known)}", text)
    folder = m[1] if m else ""
    if not folder:
        m = re.search(rf"(?i){re.escape(known)}[^\s\"'”]*{Q}\s+(?:in|into|inside|to)\s+(?:the\s+)?{Q}([\w -]{{1,40}}?){Q}\s*(?:folder|[.,;]|$)", text)
        folder = m[1] if m and (m[0].lower().endswith("folder") or m[1] in have) else ""
    return name if not folder or TOP.search(folder) else f"{folder_of(folder, have)}/{name}"


def by_example(text: str, files: list) -> str:
    """"like 20261214_scan_a.pdf", and scan_a.pdf exists: then the name is what stands around scan_a. 運動会_01.jpg、運動会_02.jpg: a number."""
    for word in re.findall(r"[^\s「」『』“”\"'（）()、。,，:：;；…]+", text):
        stem = re.sub(r"\.[A-Za-z0-9]{2,5}\.?$", "", unicodedata.normalize("NFC", word)).rstrip(".")
        for n in files:
            if len(n.stem) > 1 and n.stem in stem and stem != n.stem and not any(stem == f.stem for f in files) and (word.rstrip(".").casefold().endswith(n.suffix.casefold()) or re.search(r"\d", stem.replace(n.stem, "", 1))):          # not "Please", because of a lease.pdf
                return stem.replace(n.stem, "{name}", 1)
    m = re.search(r"([^\s「」『』“”\"'、。,，]{1,40}?)(0{0,2}1)(\.\w{2,4})?[」』”\"]?\s*(?:[、,…~～\-]|から|と|and|to|\s)+\s*[「『“\"]?\1(0{0,2}2)(?!\d)", text)
    return m[1] + {1: "{i}", 2: "{nn}", 3: "{n}"}[len(m[2])] if m else ""


_SPOKEN = (("{last_yyyymm}", r"先月の年月|上月的?年月|last month"), ("{file_month}", r"年[-－/]?月|year[-/ ]month|yyyy-mm"), ("{today}", r"(?:今日|本日|当日)の日付|今天的?日期|当天日期|today'?s date"), ("{file_date}", r"日付|日期|(?<![A-Za-z])date(?![A-Za-z])"), ("{n}", r"番号|连番|编号|序号|(?<![A-Za-z])number(?![A-Za-z])"))


def spoken(name: str, text: str, files: bool) -> str:
    """「整理済み/年-月」, "Copies/today's date": words that stand for something, written as names. And the part after the / if the model has left it out."""
    if name and "{" not in name:
        m = re.search(rf"{re.escape(name)}/((?i:today'?s date)|[^\s」』”\"、。，]+)", text)
        if m and any(re.fullmatch(p, m[1], re.I) for _, p in _SPOKEN):
            name = f"{name}/{m[1]}"
    for token, p in _SPOKEN:
        if not files and token in ("{file_month}", "{file_date}", "{n}"):
            token = {"{file_month}": "{month}", "{file_date}": "{today}"}.get(token, "")
        if token and token not in name:
            name = re.sub(rf"(?i)(?<!\{{)(?:{p})(?![a-z_]*\}})", lambda _m: token, name, count=1)          # noqa: B023
    return name


def alive(name: str, day: dict) -> str:
    """A date of today written out -> the placeholder: the same name today, the right one next week."""
    for k in ("today", "yyyymmdd", "last_month", "last_yyyymm", "month", "yyyymm"):
        name = name.replace("{file_year}-{file_month}", "{file_month}").replace("{year}-{month}", "{month}").replace("{year}{mm}", "{yyyymm}")          # the month has its year already
        name = re.sub(rf"(?<!\d){re.escape(day[k])}(?![\d-]?\d)", f"{{{k}}}", name)
    return re.sub(r"\.?\{ext\}$", "", name)


_AS = r"[」』”\"）)]*\s*(?:のよう|のような|など|といった|みたいに|这样|之类|等等?|and so on|etc)"
_LIKE = r"(?i)(?:例|例えば|比如|例如|e\.g\.|such as|like|\bso)\s*[:：は]?\s*[「『“\"]?$"


def example_part(text: str) -> str:
    """「松.xlsx のように卓の名前で」, "so North Hall.xlsx and so on": the ending of the parts, which are called after the value."""
    for m in re.finditer(r"[^\s「」『』“”\"'（）()、。,，:：]+\.(xlsx|csv)(?![A-Za-z])", text):
        if not re.search(r"\d", m[0]) and (re.match(_AS, text[m.end():]) or re.search(_LIKE, text[max(0, m.start() - 20):m.start()])):
            return m[0]
    return ""


def new_tables(text: str, known: dict) -> list[tuple[int, str]]:
    """Names of tables that the request wants made: they end in .xlsx or .csv, do not exist, and are not given as an example."""
    there, found = {n.base for n in known["files"]}, []
    for m in re.finditer(r"[^\s「」『』“”\"'（）()、。,，:：・→]+\.(?:xlsx|csv)(?![A-Za-z])", text):
        name = re.sub(r"^.*(?:[をはへに]|存成|存为|保存为|保存成|保存到|写成|写到|做成|导出为|到|用|把|将)(?=[^.])", "", m[0])
        if m[0] in there or name in there or any(m[0].endswith(t) for t in there) or not name:
            continue
        found.append((m.end() - len(name), name))
    return [(at, name) for at, name in found if not re.search(_LIKE, text[max(0, at - 10):at]) and not (APART.search(text) and example_part(text).endswith(name))]


# ---------------------------------------------------------------- all together
def plain(steps, known: dict, text: str, cannot: list[str]) -> list[dict]:
    steps = [dict(x) for x in steps or [] if isinstance(x, dict) and x.get("do") in flows.SPEC]
    for s in steps:
        if s["do"] == "move" and str(s.get("to") or "").strip("/").casefold() in ("trash", "ごみ箱", "ゴミ箱", "回收站", "bin", "recycle bin") and s["to"] not in known["folders"]:
            s["do"] = "trash"
    away = any(AWAY.search(c) and not NOT_AWAY.search(c) and not ROWS.search(c) for c in re.split(CLAUSE, text))
    steps = [s for s in steps if s["do"] != "trash" or away and not (NOT_AWAY.search(str(s.get("q") or "")) and not AWAY.search(str(s.get("q") or "")))]          # "no PNGs" is no order to delete them
    steps = _files(steps, text, known)
    out: list[dict] = []
    turned = False
    for s in steps:
        quote, before = str(s.get("q") or ""), out[-1] if out else {}
        if s["do"] in ("move", "copy") and re.search(r"(?i)\.zip$", str(s.get("to") or "")):
            s = {"q": quote, "do": "zip", "if": s.get("if"), "name": s["to"], "remove_originals": s["do"] == "move"}
        if s["do"] in ("move", "copy"):          # the verb of the person decides: a file moved instead of copied is missed
            copy, move = bool(COPY.search(quote)), bool(MOVE.search(quote))
            s["do"] = "copy" if copy and not move else "move" if move and not copy else s["do"]
            if s["do"] == "move" and KEPT.search(text) and COPY.search(text) and not re.search(r"(?i)移|\bmov", quote):          # "I need a copy ... leave the originals"
                s["do"] = "copy"
        if s["do"] == "note" and any(flat(quote) and (flat(quote) in flat(c) or flat(c) in flat(quote)) for c in cannot):          # "I cannot fax" is said elsewhere
            continue
        if s["do"] == "note" and MAIL.search(quote):
            to, subject = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text), re.search(rf"(?i)(?:件名|主题|標題|标题|subject)(?:\s*(?:は|を|是|为|is|:|：|line))*\s*{QUOTED}", text)
            s = {"q": quote, "do": "mail", "if": s.get("if"), "to": to[0] if to else "", "subject": subject[1] if subject else (s.get("text") or "")[:40], "text": s.get("text"), "name": s.get("file") or "", "attach": False}
        if s["do"] == "dedupe" and not DEDUPE.search(text) or s["do"] == "sort" and not SORT.search(text):          # rows disappear or change places only when somebody says so
            continue
        if s["do"] == "rename" and (re.search(r"(?i)見出し|表头|heading|column name", quote) or not kinds_in(quote) and any(o["do"] == "read" for o in out) and not re.search(r"(?i)ファイル|名前|名字|文件|改名|rename|file", quote)):          # headings of a table are no files
            continue
        if s["do"] == "trash" and before.get("do") == "zip":
            before["remove_originals"] = True
            continue
        if s["do"] == "zip" and s.get("remove_originals") and not away and not MOVE.search(text):
            s["remove_originals"] = False
        if s["do"] == "zip" and before.get("do") == "trash" and re.search(r"(?i)zip|まとめ|打包|pack", str(before.get("q") or "")):          # cleared away before it was packed
            out.pop()
            s["remove_originals"] = True
        if s["do"] == "note" and (quote and not TELL.search(quote) and (LEAVE.search(quote) or s.get("if") not in ("yes", "no") and not s.get("file") and flat(s.get("text") or "")[:8] not in flat(quote)) or not s.get("file") and quote and NEVER_MIND.search(quote)):
            continue          # nobody asked to be told
        if s["do"] == "rename" and before.get("do") == "copy" and not before.get("new_name"):          # the copies get the name, never the originals
            before["new_name"] = s.get("name") or ""
            continue
        if s["do"] in ("move", "rename") and before.get("do") == "save" and before.get("one_file_per"):          # where the parts go, and what they are called
            if s["do"] == "move" and s.get("to"):
                before["name"] = f"{s['to']}/{{value}}.xlsx"
            continue
        if s["do"] == "mail" and any(o["do"] == "mail" for o in out) and len(re.findall(r"(?i)件名|主题|subject", text)) < 2:
            old = next(o for o in out if o["do"] == "mail")
            old |= {k: v for k, v in s.items() if v and k not in ("q", "do", "if", "name")}
            continue
        check = next((o for o in reversed(out) if o["do"] == "check"), None)
        if s["do"] == "check" and check and (opposite(check, s) or all(check.get(k) == s.get(k) for k in ("what", "column", "op", "n"))):          # the other way of the same question, or the question once more
            turned = opposite(check, s)
            continue
        if turned and s["do"] != "find" and (s.get("if") != "always" or not re.search(r"(?i)どちら|いずれ|最後|両方|無论|无论|都要|最后|both|either|in any case|finally", sentence(quote, text))):
            other = "yes" if s.get("if") == "no" else "no"
            if not (s.get("file") and any(o.get("file") == s["file"] and o.get("if") == other for o in out)):          # both notices in the same way: then the model meant the first question
                s["if"] = other
            check["if"] = "always"
            for o in out[out.index(check) + 1:]:
                if o.get("if") == "always":
                    o["if"] = "yes"
        if {k: v for k, v in s.items() if k != "q"} == {k: v for k, v in before.items() if k != "q"}:
            continue
        source = next((o for o in reversed(out) if o["do"] == "find"), {})
        if s["do"] in ("read", *flows.NEEDS_TABLE) and source and not any(TABLES.search(p) for p in re.split(r"[;,]", str(source.get("names") or "*"))):
            continue          # nothing in a table to do with pictures and PDFs
        out.append(s)
    out = _saves(out, text, known)
    at = next((i for i, o in enumerate(out) if o["do"] == "read"), None)
    twice = TWICE.search(text)
    if twice and at is not None and not any(o["do"] == "dedupe" for o in out):          # said, but forgotten; the words of the person are its origin
        out.insert(at + 1, {"q": twice[0], "do": "dedupe", "if": "always", "columns": []})
    out = _order(_sums(_rows(out, text, known), text, known), text, known)
    return _wording(_fork(_notes(out, text, known), text, known), text)[:flows.MAX_STEPS - 4]


def _notes(steps: list[dict], text: str, known: dict) -> list[dict]:
    """「牛舎メモ.txt に「要観察は○頭」と書く」, and no step writes it."""
    there = {n.base for n in known["files"]}
    for m in re.finditer(rf"([^\s「」『』“”\"'（）()、。,，:：・→]+\.(?:txt|eml))[」』”\"]?\s*(?:に|へ|里|中|写|:|：)[^「『“\"。\n]{{0,16}}{QUOTED}", text):
        name = re.sub(r"^.*(?:[をはへに]|在|到|把|将)(?=[^.])", "", m[1])
        if name in there or any(name in str(s.get("file") or s.get("name") or "") for s in steps) or not steps or any(s["do"] == "check" for s in steps):
            continue
        steps.append({"q": m[0], "do": "note", "if": "always", "text": _sentence(m[2]), "file": name})
    m = re.search(rf"([^\s「」『』“”\"'（）()、。,，:：・→]+\.(?:txt|eml))", text) if MAIL.search(text) else None
    to = re.search(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", text)
    body = re.search(r"(?:本文|正文)\s*(?:は|：|:|为|是)\s*[「『“\"]?([^」』”\"。\n（(]+)", text)
    subject = re.search(r"(?:件名|主题)\s*(?:は|：|:|为|是)\s*[「『“\"]?([^」』”\"。\n／/、，（(]+)", text)
    if m and to and body and subject and steps and not any(s["do"] in ("mail", "note", "check") for s in steps):
        steps.append({"q": m[0], "do": "mail", "if": "always", "to": to[0], "subject": subject[1].strip(), "text": _sentence(body[1].strip()), "name": m[1], "attach": False})
    return steps


def _saves(steps: list[dict], text: str, known: dict) -> list[dict]:
    """A table that was asked for by name and that no step makes; and the joined rows, not the sums, where the request speaks of them."""
    part = example_part(text) if APART.search(text) else ""
    for s in [s for s in steps if s["do"] == "save" and s.get("one_file_per")]:
        name = re.sub(r"\{([^{}]+)\}", lambda m: "{value}" if m[1] not in ("today", "yyyymmdd", "yyyymm", "month", "last_month", "last_yyyymm", "year") else m[0], str(s.get("name") or ""))
        s["name"] = f"{name.split('/')[0]}/{{value}}.{part.rpartition('.')[2]}" if part and "/" in name else name          # the person has shown what a part is called
    made = " ".join(str(s.get("name") or "") for s in steps if s["do"] == "save")
    for _, name in new_tables(text, known):
        stem = re.split(r"\d|\{", spoken(name.rpartition(".")[0], "", False))[0]
        if stem and stem not in made and any(s["do"] == "find" for s in steps) and not any(s["do"] in ("copy", "rename", "move") and stem in str(s.get("new_name") or s.get("name") or "") for s in steps) and not re.search(rf"{re.escape(stem)}[^\s]*\.(?:xlsx|csv)[^、。\n]{{0,12}}(?:コピー|copy|复制)", text) and not any(n.stem == stem.rstrip("_- ") for n in known["files"]):
            table = [i for i, s in enumerate(steps) if s["do"] in ("read", *flows.NEEDS_TABLE)]
            talk = next((i for i, s in enumerate(steps) if s["do"] in ("check", "note", "mail")), len(steps))
            spot = table[-1] + 1 if table else talk
            if not table:
                steps.insert(spot, {"q": name, "do": "read", "if": "always"})
                spot += 1
            steps.insert(spot, {"q": name, "do": "save", "if": "always", "name": name, "one_file_per": ""})
            made += name
    for s in steps:
        if s["do"] != "save":
            continue
        folder = str(s.get("name") or "").removesuffix(".xlsx")
        if s.get("one_file_per") and "{value}" not in folder and "/" not in folder and re.search(rf"{re.escape(folder)}{Q}(?:フォルダー?|文件夹|folder)", text):
            s["name"] = f"{folder}/{{value}}.xlsx"
        at = text.find(re.split(r"\d|\{", folder.rsplit("/", 1)[-1])[0] or "\0")
        near = text[max(0, at - 34):at + 4].rsplit("\n", 1)[-1].rsplit("。", 1)[-1] if at >= 0 else ""
        if s.get("one_file_per") and APART.search(text) or re.search(r"(?i)つなげた|つないだ|結合した|全部合わせ|まとめた表|合并后|合成的|joined|combined|all (?:the )?rows", near):
            s["rows"] = True          # not the sums that may stand before it
    return steps
