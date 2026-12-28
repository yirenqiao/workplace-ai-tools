"""Reads a regulation: who is responsible, from when it is valid, and its clauses. Plain rules, no AI.

Japanese companies write them in two ways: 規程 are numbered 「第7条（宿泊費）」 with paragraphs 「2 …」 and items
「(1) …」, manuals are numbered 「3.2 宿泊費」. Both end up as a list of clauses that can be cited.
"""
from __future__ import annotations

import re
import unicodedata

from . import dates, passages

FIELDS = {
    "number": r"(?:文書|規程|管理|文書管理)番号|文書No\.?|文書コード", "owner": r"所管(?:部署|部門|部)?|主管(?:部署|部門|部)?|担当部署|管理部署|作成部署",
    "made": r"制定(?:日|年月日)?", "revised": r"(?:最終)?(?:改定|改訂|改正)(?:日|年月日)?", "issued": r"(?:発行|発信|発令)(?:日|年月日)?",
    "effective": r"施行(?:日|年月日)?|適用(?:開始)?日|実施日|発効日", "expires": r"有効期限|適用(?:終了日|期限)|失効日|有効期間満了日|廃止日", "review": r"次回(?:見直し|改定|改訂|レビュー)(?:日|予定日|期限)?|見直し(?:期限|予定日?)",
    "version": r"版(?:数)?|バージョン|版番号|Ver\.?", "scope": r"(?:公開|閲覧|開示)(?:範囲|対象|権限|区分)|閲覧できる(?:部署|人)|配布先", "class": r"取扱(?:い)?(?:区分)?|機密(?:区分|レベル|度)|秘密区分",
}
_FIELD = re.compile("|".join(f"(?P<{k}>{v})" for k, v in FIELDS.items()))
_DATE_FIELDS = ("made", "revised", "issued", "effective", "expires", "review")
_NUM = r"[0-9０-９]+|[一二三四五六七八九十百〇]+"
_ARTICLE = re.compile(rf"^\s*(?:#+\s*)?第\s*({_NUM})\s*条(?:\s*の\s*({_NUM}))?\s*(?:[（(【［\[]\s*([^）)】］\]]{{1,40}})\s*[）)】］\]])?[\s　．.:：]*(.*)$")
_CHAPTER = re.compile(rf"^\s*(?:#+\s*)?第\s*(?:{_NUM})\s*[章節編]\s*(.{{0,40}})$")
_SECTION = re.compile(r"^\s*(?:#+\s*)?([0-9０-９]{1,3}(?:[.．\-－][0-9０-９]{1,3}){0,3})[.．、]?[\s　]+(\S.{0,45})$")
_ALONE = re.compile(r"^\s*[（(【]\s*([^）)】]{1,30})\s*[）)】]\s*$")
_PAGE = re.compile(r"^## p\.(\d+)$")
_KANJI = {c: i for i, c in enumerate("〇一二三四五六七八九")}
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
    return next((n for word, n in KINDS if word in title), 0)


def base_title(title: str) -> str:
    """「出張旅費規程_第5版（案）」 -> 「出張旅費規程」"""
    t = title.strip()
    t = re.sub(r"\.(?:md|txt|docx|pdf|xlsx|csv)$", "", t, flags=re.I)
    t = re.sub(r"[_\s\-]*(?:第?\d+(?:\.\d+)?版|v(?:er)?\.?\s*\d+(?:\.\d+)*|\d{6,8}|\d{4}年度?版?|最新版?|改定版|改訂版|旧版|新版|来年度|案|コピー|copy|確定|\(\d+\))+", "", t, flags=re.I)
    return re.sub(r"[（(][^（）()]*(?:版|案|改定|改訂)[^（）()]*[）)]", "", t).strip(" _-　")


def _depts(value: str) -> list[str] | None:
    """None = everybody. 「営業部、工事部」 -> two departments."""
    parts = [p.strip(" 　。") for p in re.split(r"[、,，/／・;；]|および|及び|と(?=[^、]{2,}部)", norm(value)) if p.strip(" 　。")]
    if not parts or any(re.fullmatch(r"全社(?:員|公開)?|社内(?:全体|公開)?|全員|全部署|全従業員|公開|社員(?:全員)?|制限なし|なし", p) for p in parts):
        return None
    return [re.sub(r"(?:のみ|だけ|限り|に限る|限定)$", "", p) for p in parts]


def _head(lines: list[str]) -> tuple[dict, int]:
    """The fields in front of the first clause, also when they stand in a table, and how many lines they take."""
    out, last = {}, 0
    for i, raw in enumerate(lines[:60]):
        line = norm(raw).strip()
        if _ARTICLE.match(line) or _CHAPTER.match(line) and i > 1:
            break
        cells = [c.strip() for c in line.strip("|").split("|")] if line.startswith("|") else [line]
        joined = " ".join(cells) if len(cells) > 1 else line
        for m in _FIELD.finditer(joined):
            before, rest = joined[:m.start()], joined[m.end():]
            if before and not re.search(r"[\s　:：|、,（(]$", before) or not re.match(r"[\s　]*[:：=]|[\s　]+\S|[\s　]*(?=\d{4}|令和|平成|昭和)", rest):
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
    out["level"] = "confidential" if re.search(r"機密|極秘|秘|限定", head.get("class", "")) else ""
    # 「附則 この規程は、2026年4月1日から施行する。」
    enforced = [d for m in re.finditer(rf"({dates.ANY})\s*(?:から|より|に|をもって)\s*(?:施行|適用|実施)", norm(text)) if (d := dates.day(m.group(1)))]
    if not out["effective"] and enforced:
        out["effective"] = max(enforced)
    out["effective"] = out["effective"] or out["issued"] or out["revised"] or out["made"]
    out["clauses"] = _clauses(body)
    out["warnings"] = [w for w, bad in (("no_date", not out["effective"]), ("no_owner", not out["owner"]), ("no_scope", out["scope"] == [])) if bad]
    return out


def _clauses(lines: list[str]) -> list[dict]:
    articles = sum(bool(_ARTICLE.match(line)) for line in lines)
    articles = articles >= 2 or articles == 1 and not any(_SECTION.match(line) for line in lines)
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


def label(clause: dict) -> str:
    """「第7条（宿泊費）」「3.2 宿泊費」"""
    no, heading = clause["no"], clause["heading"]
    if no.startswith("第"):
        return f"{no}（{heading}）" if heading else no
    return f"{no} {heading}".strip() or (f"p.{clause['page']}" if clause.get("page") else "")
