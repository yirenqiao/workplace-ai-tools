"""Reads a regulation: who is responsible, from when it is valid, and its clauses. Plain rules, no AI.

English policies are numbered "7. Accommodation" with paragraphs "7.2 Hotel costs are ...", or "Section 7 - Accommodation". Japanese companies write them in two ways: 規程 are numbered 「第7条（宿泊費）」 with paragraphs 「2 …」 and items
「(1) …」, manuals are numbered 「3.2 宿泊費」. Both end up as a list of clauses that can be cited.
"""
from __future__ import annotations

import re
import unicodedata

from . import dates, passages, words_en

FIELDS = {
    "number": r"(?:Document|Policy|Procedure|Reference|Doc\.?)[ ](?:number|no\.?|ref(?:erence)?|ID|code)|Reference|(?:文書|規程|管理|文書管理)番号|文書No\.?|文書コード", "owner": r"(?:Policy |Document |Procedure )?[Oo]wner|Owned by|Owning department|Responsible (?:department|team|person)|Department|所管(?:部署|部門|部)?|主管(?:部署|部門|部)?|担当部署|管理部署|作成部署",
    "made": r"First issued|Adopted(?: on)?|Approved(?: on)?(?! by)|Created(?: on)?|制定(?:日|年月日)?", "revised": r"(?:Last |Date )?(?:[Rr]evised|[Aa]mended|[Uu]pdated|[Mm]odified)(?: on)?|Revision date|Last (?:review(?:ed)?|update|change)|(?:最終)?(?:改定|改訂|改正)(?:日|年月日)?", "issued": r"Issued(?: on)?|(?:Date of )?[Ii]ssue(?: date)?(?! no)|Published(?: on)?|Publication date|(?:発行|発信|発令)(?:日|年月日)?",
    "effective": r"(?:Effective|In force|Valid|Applies|In effect)(?: date| from| as of| on)|Effective|Start date|施行(?:日|年月日)?|適用(?:開始)?日|実施日|発効日", "expires": r"Expir(?:y|es|ation)(?: date| on)?|Valid (?:until|to)|End date|Withdrawn(?: on)?|Superseded(?: on)?|有効期限|適用(?:終了日|期限)|失効日|有効期間満了日|廃止日", "review": r"Next [Rr]eview(?: date| due)?|Review (?:date|due|by)|Due for review|次回(?:見直し|改定|改訂|レビュー)(?:日|予定日|期限)?|見直し(?:期限|予定日?)",
    "version": r"Version(?: number| no\.?)?|Issue no\.?|Revision(?: number| no\.?)?|Edition|版(?:数)?|バージョン|版番号|Ver\.?", "scope": r"Audience|Distribution|Visible to|Readers|Access(?: for)?|Who can (?:read|see) (?:it|this)|Circulation|(?:公開|閲覧|開示)(?:範囲|対象|権限|区分)|閲覧できる(?:部署|人)|配布先", "class": r"Classification|Confidentiality|Handling|Sensitivity|Security (?:class|marking)|取扱(?:い)?(?:区分)?|機密(?:区分|レベル|度)|秘密区分",
}
_FIELD = re.compile("|".join(f"(?P<{k}>{v})" for k, v in FIELDS.items()))          # the longer words first: "Last reviewed" is no "review"
_DATE_FIELDS = ("made", "revised", "issued", "effective", "expires", "review")
_NUM = r"[0-9０-９]+|[一二三四五六七八九十百〇]+"
_ARTICLE = re.compile(rf"^\s*(?:#+\s*)?第\s*({_NUM})\s*条(?:\s*の\s*({_NUM}))?\s*(?:[（(【［\[]\s*([^）)】］\]]{{1,40}})\s*[）)】］\]])?[\s　．.:：]*(.*)$")
_CHAPTER = re.compile(rf"^\s*(?:#+\s*)?第\s*(?:{_NUM})\s*[章節編]\s*(.{{0,40}})$")
_SECTION = re.compile(r"^\s*(?:#+\s*)?([0-9０-９]{1,3}(?:[.．\-－][0-9０-９]{1,3}){0,3})[.．、]?[\s　]+(\S.{0,45})$")
_PART = re.compile(r"^\s*(?:#+\s*)?(?:Part|Chapter)\s+(?:\d{1,3}|[A-Z]|[IVX]{1,5})\b[\s.:)–—-]*(.{0,60})$")
_NAMED = re.compile(r"^\s*(?:#+\s*)?((?:Section|Article|Clause|Rule|Appendix|Annex|Schedule)\s+(?:\d{1,3}(?:\.\d{1,3}){0,3}|[A-Z]))\b(?!\s*(?:of|and|or|to|above|below|applies|does|is|are|says|sets)\b)[\s.:)–—-]*(.*)$")
_PARAGRAPH = re.compile(r"^\s*(?:#+\s*)?(\d{1,3}(?:\.\d{1,3}){0,3})[.)]?\s+(\S.*)$")
_ALONE = re.compile(r"^\s*[（(【]\s*([^）)】]{1,30})\s*[）)】]\s*$")
_PAGE = re.compile(r"^## p\.(\d+)$")
_KANJI = {c: i for i, c in enumerate("〇一二三四五六七八九")}
KINDS_EN = ((r"polic(?:y|ies)|regulations?|rules|handbook|code of", 3), (r"standards?|procedures?|process|directive|requirements|plan", 2),
            (r"guid(?:e|es|elines?|ance)|manual|how to|instructions?|steps|FAQ|leaflet|overview|checklist|quick start|tips", 1))
KINDS = (("規則", 3), ("規程", 3), ("規定", 3), ("細則", 2), ("基準", 2), ("要領", 2), ("内規", 2), ("通達", 2), ("計画", 2), ("マニュアル", 1), ("手順", 1), ("手引き", 1), ("手引", 1), ("ガイド", 1), ("しおり", 1), ("案内", 1), ("FAQ", 1))


def norm(text: str) -> str:
    return unicodedata.normalize("NFKC", text)


def number(text: str) -> int:
    """「十二」「１２」「12」 -> 12"""
    text = norm(text)
    if text.isdigit():
        return int(text)
    total, digit = 0, 0
    for ch in text:
        if ch == "百":
            total, digit = total + (digit or 1) * 100, 0
        elif ch == "十":
            total, digit = total + (digit or 1) * 10, 0
        else:
            digit = _KANJI.get(ch, 0)
    return total + digit


def rank(title: str) -> int:
    """3 = 規程, 2 = 細則 and the like, 1 = manual, 0 = unknown. A regulation goes before the manual that explains it."""
    if words_en.is_english(title):         # the last word says what it is: "Expenses policy: a short guide" is a guide
        found = [(m.start(), n) for word, n in KINDS_EN for m in re.finditer(rf"\b(?:{word})\b", title.replace("_", " "), re.I)]
        return max(found)[1] if found else 0
    return next((n for word, n in KINDS if word in title), 0)


def base_title(title: str) -> str:
    """「出張旅費規程_第5版（案）」 -> 「出張旅費規程」"""
    t = title.strip()
    t = re.sub(r"\.(?:md|txt|docx|pdf|xlsx|csv)$", "", t, flags=re.I)
    t = re.sub(r"[_\s\-]*(?:第?\d+(?:\.\d+)?版|(?<![A-Za-z])v(?:er)?\.?\s*\d+(?:\.\d+)*|\d{6,8}|\d{4}年度?版?|最新版?|改定版|改訂版|旧版|新版|来年度|案|コピー|copy|確定|\(\d+\))+", "", t, flags=re.I)
    if words_en.is_english(t):          # "Travel policy v5 (draft)", "Travel policy - 5th edition, from April 2027" -> "Travel policy"
        t = re.sub(r"[\s_,–—-]*[(\[][^()\[\]]*\b(?:draft|version|v\d|edition|revised|old|new|from|until|superseded|withdrawn|copy|final|20\d\d)\b[^()\[\]]*[)\]]", "", t, flags=re.I)
        t = re.sub(r"(?:[\s_,–—-]+(?:version\s*\d+(?:\.\d+)*|v\.?\s*\d+(?:\.\d+)*|\d+(?:st|nd|rd|th) edition|edition \d+|draft|final|old|new|latest|copy|superseded|next year|FY\s?\d{2,4}|(?:\d{1,2} )?(?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* 20\d\d|20\d\d(?:[-/]\d{2,4}){0,2}|(?:from|valid from|until) \S+ ?20\d\d))+$", "", t, flags=re.I)
    return re.sub(r"[（(][^（）()]*(?:版|案|改定|改訂)[^（）()]*[）)]", "", t).strip(" _-　")


def _depts(value: str) -> list[str] | None:
    """None = everybody. 「営業部、工事部」 -> two departments. [] = nobody can tell: "All staff who drive a van" is no department, and it is not everybody either."""
    value = re.sub(r"^\s*(?:all|every) (?:staff|employees|colleagues|members of staff) (?:in|of|from) (?:the )?", "", value, flags=re.I)
    if re.match(r"\s*(?:all|every|any)?\s*(?:staff|employees|colleagues|people|anyone|everyone|those) (?:who|that|with|at|on)\b", value, re.I):
        return []
    parts = [p.strip(" 　。") for p in re.split(r"[、,，/／・;；]|および|及び|と(?=[^、]{2,}部)|\s+(?:and|&)\s+(?:the )?", norm(value)) if p.strip(" 　。")]
    if not parts or any(re.fullmatch(r"全社(?:員|公開)?|社内(?:全体|公開)?|全員|全部署|全従業員|公開|社員(?:全員)?|制限なし|なし|(?:all|every)(?: (?:staff|employees?|departments|colleagues|members of staff))?|everyone|everybody|(?:the )?(?:whole|entire) company|company[- ]wide|public|unrestricted|no restrictions?|none", p, re.I) for p in parts):
        return None
    return [re.sub(r"(?:のみ|だけ|限り|に限る|限定)$|^(?:the|only)\s+|\s+(?:only|department|team|staff)$", "", p, flags=re.I) for p in parts]


def _head(lines: list[str]) -> tuple[dict, int]:
    """The fields in front of the first clause, also when they stand in a table, and how many lines they take."""
    out, last = {}, 0
    for i, raw in enumerate(lines[:60]):
        line = norm(raw).strip()
        if _ARTICLE.match(line) or _CHAPTER.match(line) and i > 1 or _NAMED.match(line) or _PART.match(line) or i > 1 and re.match(r"1[.)]?\s+[A-Z]", line.lstrip("# ")):
            break
        cells = [c.strip() for c in line.strip("|").split("|")] if line.startswith("|") else [line]
        joined = " ".join(cells) if len(cells) > 1 else line
        for m in _FIELD.finditer(joined):
            before, rest = joined[:m.start()], joined[m.end():]
            if before and not re.search(r"[\s　:：|、,（(]$", before) or not re.match(r"[\s　]*[:：=]|[\s　]+\S|[\s　]*(?=\d{4}|令和|平成|昭和)", rest):
                continue
            if words_en.is_english(joined) and not re.match(r"[\s*]*[:：=|]", rest) and len(cells) < 2:        # "Department heads approve ..." is a sentence
                continue
            key, value = m.lastgroup, re.sub(r"^[\s　]*[:：=]?[\s　]*", "", rest)
            if key in _DATE_FIELDS:
                d = re.match(dates.ANY, value)
                if d and (found := dates.day(d.group())):
                    out[key] = max(out[key], found) if key == "revised" and key in out else out.get(key, found)
                    last = i + 1
            elif value and len(value) <= 80 and key not in out:
                stop = _FIELD.search(value) if key != "version" else None      # several fields in one line
                out[key] = value[:stop.start()].strip(" 　|、,") if stop and stop.start() > 0 else value.strip()
                last = i + 1
    return out, last


def parse(text: str, name: str = "") -> dict:
    """{title, number, owner, version, made, revised, issued, effective, expires, review, scope, level, clauses, warnings}"""
    lines = [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]
    first = next((i for i, line in enumerate(lines) if line.strip() and not _PAGE.match(line)), 0)
    title = re.sub(r"^#+\s*", "", lines[first]).strip() if lines else ""
    if not title or len(title) > 60 or _FIELD.match(norm(title)) or title.startswith("|") or _ARTICLE.match(title):
        title, first = "", first - 1
    head, used = _head(lines[first + 1:])
    body = lines[first + 1 + used:]
    out = {"title": base_title(title or name) or name, **{k: head.get(k, "") for k in FIELDS if k not in ("scope", "class")}}
    out["scope"] = _depts(head["scope"]) if "scope" in head else []         # [] = nobody has said it yet
    out["level"] = "confidential" if re.search(r"機密|極秘|秘|限定|confidential|restricted|secret|sensitive|limited", head.get("class", ""), re.I) else ""
    # 「附則 この規程は、2026年4月1日から施行する。」
    enforced = [d for m in re.finditer(rf"({dates.ANY})\s*(?:から|より|に|をもって)\s*(?:施行|適用|実施)", norm(text)) if (d := dates.day(m.group(1)))]
    if not out["effective"] and enforced:
        out["effective"] = max(enforced)
    if not out["effective"] and (m := re.search(rf"\b(?:takes? effect|comes? into (?:force|effect)|(?:is|are) (?:effective|in force|valid)|appl(?:y|ies)|effective)(?: on| from| as of| as from)*\s+({dates.ANY})", norm(text), re.I)):
        out["effective"] = dates.day(m[1]) or ""
    out["effective"] = out["effective"] or out["issued"] or out["revised"] or out["made"]
    out["clauses"] = _clauses(body)
    out["warnings"] = [w for w, bad in (("no_date", not out["effective"]), ("no_owner", not out["owner"]), ("no_scope", out["scope"] == [])) if bad]
    return out


def _clauses(lines: list[str]) -> list[dict]:
    articles = sum(bool(_ARTICLE.match(line)) for line in lines)
    articles = articles >= 2 or articles == 1 and not any(_SECTION.match(line) for line in lines)
    if words_en.is_english("\n".join(lines), 40):
        return _clauses_en(lines)
    out: list[dict] = []
    chapter, page, waiting = "", 0, ""
    parents: dict[int, str] = {}
    now: dict | None = None

    def begin(no: str, heading: str, rest: str = "") -> None:
        nonlocal now
        now = {"no": no, "heading": heading.strip(), "chapter": chapter, "page": page, "lines": [rest.strip()] if rest.strip() else []}
        out.append(now)
    for raw in lines:
        line = raw.strip(" \u3000\t")        # quoted later word for word, so it stays as it was written
        if not line:
            continue
        if m := _PAGE.match(line):
            page = int(m[1])
            continue
        if m := _CHAPTER.match(line):
            chapter, now = m[1].strip(), None
            continue
        if articles:
            m = _ARTICLE.match(line)
            if m and not re.match(r"[にのをはがで、及又]", m[4] or ""):        # not 「第5条の規定により」 inside a sentence
                begin(f"第{number(m[1])}条" + (f"の{number(m[2])}" if m[2] else ""), m[3] or waiting, m[4])
                waiting = ""
                continue
            if re.fullmatch(r"附\s*則.{0,12}", line):
                begin("附則", "附則")
                continue
            if m := _ALONE.match(line):          # （目的） in the line above 第1条
                waiting = m[1]
                continue
            if waiting and now is not None:
                now["lines"].append(f"（{waiting}）")
                waiting = ""
        else:
            m = _SECTION.match(line)
            if m and not m[2].endswith(("。", "．", "、")) and not re.match(r"(?:年|月|日|時|分|円|名|人|回|件|[%％]|か月|週間?|つ|台|枚)(?![\u3400-\u9fff々ァ-ヶ])", m[2]):
                no = re.sub(r"[\-－]", ".", norm(m[1]))
                depth = no.count(".")
                parents = {k: v for k, v in parents.items() if k < depth} | {depth: m[2].strip()}
                chapter = " ＞ ".join(v for k, v in sorted(parents.items()) if k < depth)
                begin(no, m[2])
                continue
            if m := re.match(r"^(#{1,4})\s+(.+)$", line):
                chapter = ""
                begin("", m[2])
                continue
        if now is None:
            begin("", "")
        now["lines"].append(line)
    out = [{**c, "text": "\n".join(c.pop("lines"))} for c in out]
    out = [c for c in out if c["text"]]
    if len(out) < 2 and not any(c["no"] for c in out) and lines:      # nothing that can be counted: passages of a readable length
        out = [{"no": "", "heading": p["heading"], "chapter": "", "page": 0, "text": p["text"]} for p in passages.split("\n".join(lines))]
    return out


def _is_heading(text: str) -> bool:
    """"Accommodation", "Company sick pay", "Who can approve a purchase", "When you are paid": a question or a clause without a full stop is a heading, too."""
    if len(text) > 70 or len(text.split()) > 10 or re.search(r"[.;,:!]$", text):
        return False
    return bool(text.endswith("?") or re.match(r"(?:Who|What|When|Where|Which|How|Why)\b", text) or re.match(r"If\b", text) and len(text.split()) <= 7
                or not re.search(r"\b(?:must|shall|may not|is|are|will|should|can|cannot|pays|(?:you|we|they|staff|employees) pay|has to|have to)\b", text))


def _clauses_en(lines: list[str]) -> list[dict]:
    """"7. Accommodation" opens a section, "7.2 Hotel costs are ..." is a clause of it, and so is "7.2 Hotels" with the text in the lines below."""
    named = sum(bool(_NAMED.match(line)) for line in lines) >= 2
    dotted = any((m := _PARAGRAPH.match(line)) and "." in m[1] for line in lines)
    out: list[dict] = []
    chapter, page = "", 0
    parents: dict[int, str] = {}
    now: dict | None = None

    def begin(no: str, heading: str, rest: str = "") -> None:
        nonlocal now
        now = {"no": no, "heading": heading.strip(), "chapter": chapter, "page": page, "lines": [rest.strip()] if rest.strip() else []}
        out.append(now)
    lines = [line for line in lines if line.strip()]
    for raw, following in zip(lines, [*lines[1:], ""]):
        line = raw.strip()
        if m := _PAGE.match(line):
            page = int(m[1])
            continue
        bare = re.sub(r"\*\*", "", line)
        if m := _PART.match(bare):
            chapter, now, parents = m[1].strip(), None, {}
            continue
        if m := _NAMED.match(bare):
            title = m[2].strip(" *()") if _is_heading(m[2].strip(" *()")) else ""
            parents = {0: title} if title else {}
            begin(re.sub(r"\s+", " ", m[1]), title, "" if title else m[2])
            continue
        m = _PARAGRAPH.match(bare)
        if m and not re.match(r"(?:%|per cent|days?|weeks?|months?|hours?|people|pounds|years?|copies|staff|(?:January|February|March|April|May|June|July|August|September|October|November|December))\b", m[2]):
            no, rest = m[1], m[2].strip()
            depth, heading = no.count("."), _is_heading(rest) or len(rest) <= 90 and not rest.endswith(".") and (line.startswith("#") or bool(re.match(rf"\s*#*\s*{re.escape(no)}\.1\b", following)))
            if depth or heading and (line.startswith("#") or not named) and (dotted or line.startswith("#") or rest[0].isupper()):
                if depth == 0 and now is not None and not line.startswith("#") and not dotted and now["lines"] and re.match(r"\d", now["lines"][-1]):
                    now["lines"].append(line)          # one more step of a list
                    continue
                parents = {k: v for k, v in parents.items() if k < depth}
                chapter = " > ".join(v for _, v in sorted(parents.items()))
                begin(no, rest if heading else "", "" if heading else rest)
                if heading:
                    parents[depth] = rest
                continue
        if (m := re.match(r"^(#{1,4})\s+(.+)$", line)) and not named:
            chapter, parents = "", {}
            begin("", m[2])
            continue
        if now is None:
            begin("", "")
        now["lines"].append(line)
    out = [{**c, "text": "\n".join(c.pop("lines"))} for c in out]
    out = [c for c in out if c["text"]]
    if len(out) < 2 and not any(c["no"] for c in out) and lines:
        out = [{"no": "", "heading": p["heading"], "chapter": "", "page": 0, "text": p["text"]} for p in passages.split("\n".join(lines))]
    return out


def label(clause: dict) -> str:
    """「第7条（宿泊費）」「3.2 宿泊費」 "7.2 Hotels", "7.2 (Accommodation)", "Section 7: Hotels" in words that a person can find again."""
    no, heading = clause["no"], clause["heading"]
    if no and not heading and no[0].isdigit() and clause.get("chapter") and words_en.is_english(clause["chapter"]):
        return f"{no} ({clause['chapter'].split(' > ')[-1]})"
    if re.match(r"[A-Z][a-z]+ ", no):
        return f"{no}: {heading}" if heading else no
    if no.startswith("第"):
        return f"{no}（{heading}）" if heading else no
    return f"{no} {heading}".strip() or (f"p.{clause['page']}" if clause.get("page") else "")
