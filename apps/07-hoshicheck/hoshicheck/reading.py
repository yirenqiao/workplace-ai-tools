"""Takes the papers of a company apart: clauses, tables, mails, and what kind of sentence each one is.

The scheme asks for different things. 「定めていること」 needs a rule. 「点検していること」 needs a record with a date. 「把握していること」
needs a list that is really filled in. So every sentence and every table gets a kind here, before anything is judged:

rule   an obligation:            「申請し、承認を受けなければならない」「〜とする」「〜してください」
done   something that happened:  「6月12日に点検しました」, a row with a date in a record, a mail that was sent
weak   not a rule yet:           「望ましい」「努める」「検討中」「予定」
is     a description:            「〜している」
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from ai_core import dates, regulation

RULE, DONE, WEAK, IS = "rule", "done", "weak", "is"

_WEAK = re.compile(r"望まし|好まし|努め|努力|心がけ|心掛け|推奨|できるだけ|できる限り|可能な限り|なるべく|できれば|検討(?!会|委員|結果|し(?:た|、))|(?<!復旧)(?<!終了)(?<!利用終了)予定(?!日|外|表)|今後(?:は)?.{0,20}(?:する|進め|整備|作成)|(?:作成|策定|整備|準備|調整|見直し)中|未(?:作成|策定|整備|実施|定|対応|設定)|これから|考えて(?:いる|います|おり)|したい(?:と|です|。|$)|つもり|案の段階|草案|ドラフト|別(?:に|途)(?:これを)?(?:定め|協議)|その都度(?:決め|判断)|状況を見て|折を見て")
_RULE = re.compile(r"(?:なければならない|なければなりません|ものとする|こととする|ことにする|ことにします|ことになっ|とする|とします|すること|しないこと|ないこと|こと|禁止(?:する|します)?|禁ずる|禁じる|認めない|認めません|できない|できません|ならない|なりません|てください|て下さい|ないでください|しましょう|(?:必須|厳禁|不可|ルール|決まり|きまり|原則|義務|ダメ|だめ|ナシ|NG|アウト|OK|論外)(?:です|だ|とする|とします)?|(?:う|く|す|つ|ぬ|む|る|ぐ|ぶ)|(?:い|き|し|ち|り|ぎ|び|み|え|け|せ|て|ね|め|れ|げ|べ)ます)$")
_DONE = re.compile(r"(?:しました|ました|した|った|んだ|いた|済み|済|完了|実施|終了|配布|共有|回覧|掲載|異常なし|問題なし)$")
_IS = re.compile(r"(?:ている|ています|ており|てある|てあります|である|です|だ)$")
_NOT = re.compile(r"(?:て|で)いない|(?:て|で)いません|(?:て|で)おらず|(?:て|で)ありません|(?:は|が|も)ない$|(?:は|が|も)なし$|(?:は|が|も)ありません|存在しない|未(?:作成|策定|整備|実施|設定|対応|導入|変更)|していなかった|できていな|(?:出|来|付か|含ま|残ら|届か|分から)(?:ない|ません)$|(?:て|で)(?:いない|いません)(?:ので|ため|から|が、|けど)")
_MAIL = re.compile(r"(?m)^\s*(?:#+\s*)?[*\-・]?\s*(?:件名|題名|Subject|宛先|To|From|差出人|送信者|送信日時|日時|Date|投稿日|投稿者|配信日)\s*[:：]", re.I)
_NOTICE = re.compile(r"お知らせ|通知|周知|案内|連絡|回覧|掲示|メール|ニュース|社内報|投稿|チャット")
_RECORD = re.compile(r"記録|実績|報告|議事録|受講|結果|点検表|履歴|ログ|棚卸|レビュー|実施(?:状況|一覧)")
_CONTRACT = re.compile(r"契約|覚書|誓約|合意書|NDA|約款|仕様書|利用規約", re.I)
_LEDGER = re.compile(r"台帳|一覧|リスト|管理表|目録|資産|インベントリ|名簿|連絡先|連絡網")
_SETTING = re.compile(r"設定|構成|コンフィグ|config|パラメータ|ポリシー(?:値|一覧)|設定値", re.I)
_DRAFT = re.compile(r"[（(【]\s*(?:案|素案|草案|ドラフト|検討用|未承認|旧|廃止)\s*[）)】]|(?:^|[_\s])(?:案|素案|草案|ドラフト|旧版|draft|old)(?:$|[_\s.])|\b(?:draft|old)\b", re.I)
_DATE = re.compile(dates.ANY)
_MONTH = re.compile(r"(\d{4})\s*年\s*(\d{1,2})\s*月(?!\s*\d)|(\d{4})[-/](\d{1,2})(?![-/\d])|(令和|平成)\s*(元|\d{1,2})\s*年\s*(\d{1,2})\s*月(?!\s*\d)")
_SENTENCE = re.compile(r"[^。！？!?\n]+[。！？!?]?")
BLANK = {"", "-", "―", "—", "ー", "－", "?", "？", "不明", "未記入", "未定", "未確認", "要確認", "未登録", "空欄", "n/a", "tbd", "none", "nan", "確認中", "調査中"}


def norm(text: str) -> str:
    return unicodedata.normalize("NFKC", str(text)).replace("\u3000", " ")


def days(text: str) -> list[date]:
    """Every date in a text. 「2026年6月」 counts as the last thing that is certain: its first day."""
    text = norm(text)
    out = [date.fromisoformat(d) for m in _DATE.finditer(text) if (d := dates.day(m.group()))]
    rest = _DATE.sub(" ", text)
    for m in _MONTH.finditer(rest):
        if d := dates.day(re.sub(r"\s", "", m.group())):
            out.append(date.fromisoformat(d))
    return out


def kind_of(sentence: str) -> str:
    """rule / done / weak / is, by the way a Japanese sentence ends."""
    s = re.sub(r"[\s。．.！!？?、,・:：;；]+$", "", re.sub(r"[（(][^（）()]*[）)]\s*[。．]?$", "", norm(sentence).strip()))
    if _WEAK.search(s):
        return WEAK
    if re.search(r"(?:て|で)(?:いる|います|おります|ある|あります)$|である$", s):
        return IS
    if _RULE.search(s) or re.search(r"(?:のみ|限り|だけ)(?:使用|利用)?可$", s):
        return RULE
    if _DONE.search(s):
        return DONE
    if _IS.search(s):
        return IS
    return RULE if re.search(r"以上|以内|以下|ごと|毎(?:日|週|月|年)|年\s*\d+\s*回|必ず|禁止|とおり|による$|のこと$", s) else IS


def negated(sentence: str) -> bool:
    """「設定していない」「手順はない」: the words are there, and it says the opposite."""
    s = re.sub(r"[\s。．.！!？?、,]+$", "", norm(sentence).strip())
    return bool(_NOT.search(s)) and not re.search(r"(?:て|で)(?:いない|いません)(?:か|こと|者|人|もの|場合|とき|端末|機器|ソフト|ID|アカウント|パソコン|PC|通信|サーバ)", s)


@dataclass
class Unit:
    """One clause, one mail or one table: the smallest thing that is quoted."""
    doc: str
    name: str
    label: str
    text: str
    kind: str                       # rule / record / notice / ledger / setting / contract
    head: str = ""                  # title of the paper + chapter + heading, for the topic
    columns: list[str] = field(default_factory=list)
    rows: list[list[str]] = field(default_factory=list)
    day: date | None = None         # the newest date of a mail or a record
    draft: bool = False
    source: str = ""                # empty: a file; otherwise the application it came from
    sentences: list[tuple[str, str]] = field(default_factory=list)
    context: str = ""               # the clause to which a table belongs
    ruled: bool = False             # a table inside a regulation is part of the regulation

    def about(self) -> str:
        return f"{self.head} {self.context}\n{self.text}"


@dataclass
class Paper:
    id: str
    name: str
    title: str
    version: str
    effective: str
    revised: str
    units: list[Unit]
    people: str = ""                # the clause that says for whom the paper is
    draft: bool = False
    source: str = ""
    level: str = "internal"

    def cite(self) -> str:
        """「情報セキュリティ規程（第3版）」"""
        return self.title + (f"（{self.version}）" if self.version else "")


def _sentences(text: str) -> list[tuple[str, str]]:
    """(sentence, kind). An item of a list inherits the kind of the line that leads to it: 「次のことを守ること。(1) …」"""
    out, lead = [], ""
    for line in text.split("\n"):
        line = line.strip()
        if not line or line.startswith(("|", "#")) or _MAIL.match(line) and not re.search(r"件名|題名|Subject", line[:14], re.I):
            continue
        item = re.match(r"^\s*(?:[-*・●○◯■□◆▪•✓☑]|[（(]?[0-9０-９a-zA-Zア-ン一二三四五六七八九十]{1,2}[)）.．、]|[①-⑳])\s*", line)
        for m in _SENTENCE.finditer(line):
            s = m.group().strip()
            if len(s) < 2:
                continue
            k = kind_of(s)
            if item and k == IS and lead:
                k = lead
            out.append((s, k))
        if not item:
            lead = out[-1][1] if out and re.search(r"次|以下|下記|とおり|通り|[:：]$", line) else ""
    return out


def tables(text: str) -> tuple[list[tuple[str, list[str], list[list[str]]]], str]:
    """[(heading above it, columns, rows)] and the text without the tables."""
    found, rest, block, heading = [], [], [], ""

    def flush() -> None:
        rows = [[c.strip() for c in re.split(r"(?<!\\)\|", r.strip().strip("|"))] for r in block if not re.fullmatch(r"\s*\|?[\s:|\-]+\|?\s*", r)]
        block.clear()
        # the header is the first row that is mostly filled; titles above it are left out
        width = max((len(r) for r in rows), default=0)
        start = next((i for i, r in enumerate(rows) if sum(bool(c) for c in r) >= max(2, width * .6)), 0)
        if rows and width > 1:
            top = " ".join(c for r in rows[:start] for c in r if c)
            body = [r + [""] * (len(rows[start]) - len(r)) for r in rows[start + 1:] if any(r)]
            notes = [r for r in body if width >= 5 and sum(bool(c) for c in r) <= 2]          # a remark below the list is not a line of the list
            rest.extend(" ".join(c for c in r if c) for r in notes)
            body = [r for r in body if r not in notes]
            for above, r in zip(body, body[1:]):          # 「同上」
                r[:] = [a if re.fullmatch(r"(?:同上|〃|々|同)", c) else c for a, c in zip(above, r)]
            found.append((f"{heading} {top}".strip(), rows[start], body))
        elif rows:
            rest.extend(" ".join(r) for r in rows)
    for line in text.split("\n"):
        if line.lstrip().startswith("|"):
            block.append(line)
            continue
        if block:
            flush()
        if m := re.match(r"^#{1,4}\s+(.+)$", line):
            heading = m[1].strip()
        rest.append(line)
    if block:
        flush()
    return found, "\n".join(rest)


def _table_kind(name: str, columns: list[str], rows: list[list[str]]) -> str:
    head = " ".join(columns)
    if re.search(r"設定値|設定項目|現在値", head) or re.search(r"設定(?:一覧|控|表)", name) and re.search(r"設定|値|状態", head):
        return "setting"
    if re.search(r"(?:点検|実施|受講|実行|確認|教育|訓練|発生|開催|取得|共有|周知|配布|説明)(?:した)?(?:年月)?日(?!数|程)|実施時期|受講状況|^(?:年月日|日付|日時)", head) or any(re.fullmatch(r"(?:年月日|日付|日時|日|実施年月)", c) for c in columns):
        return "record"
    if _SETTING.search(name + head) or re.search(r"設定値|設定項目|現在値|パラメータ|状態|有効|ルール(?:No|番号)", head):
        return "setting"
    if _RECORD.search(name) and not _LEDGER.search(name):
        return "record"
    return "ledger"


_POST = re.compile(r"^\s*(?:\[|【)?(\d{4}[-/.年]\d{1,2}[-/.月]\d{1,2}日?)(?:\([^)]*\)|（[^）]*）)?[ T　]+(\d{1,2}:\d{2})(?::\d{2})?(?:\]|】)?\s*(\S.{0,30})?$")
_ARTICLE = re.compile(r"(?m)^\s*(?:#+\s*)?第\s*[0-9０-９一二三四五六七八九十百]+\s*条")


def _tidy(text: str) -> str:
    """Headings that people make by hand (bold lines, ■) become headings, and columns made with spaces become tables."""
    out, block = [], []

    def flush() -> None:
        if len(block) >= 3:
            out.extend("| " + " | ".join(c) + " |" for _, c in block)
        else:
            out.extend(line for line, _ in block)
        block.clear()
    for line in text.split("\n"):
        plain = line.strip()
        cells = [c for c in re.split(r"\t+|[ \u3000]{2,}", plain) if c]
        if len(cells) >= 3 and not plain.startswith(("|", "#", "[")) and (not block or abs(len(cells) - len(block[0][1])) <= 1) and max(map(len, cells)) <= 40:
            block.append((line, cells))
            continue
        flush()
        if m := re.fullmatch(r"\*\*(.{2,40}?)\*\*[:：]?\s*([（(][^（）()]{1,40}[）)])?", plain):
            line = "### " + m[1] + (m[2] or "")
        elif re.fullmatch(r"【\s*(?:議題|議案|報告|第)?\s*[0-9０-９一二三四五六七八九十]*\s*】\s*[^。]{2,40}", plain):
            line = "## " + plain
        elif (m := re.fullmatch(r"[■◆□◇▼●]\s*([^。]{2,40})", plain)) and not re.search(r"[:：]\s*\S{12,}", plain):
            line = "## " + m[1]
        out.append(line)
    flush()
    return "\n".join(out)


def _markdown(text: str) -> list[dict]:
    """Clauses of a page that has real headings. Its numbered lists stay lists."""
    out, now, above = [], None, ""
    for line in text.split("\n"):
        if m := re.match(r"^(#{1,4})\s+(.+?)\s*#*$", line):
            depth, name = len(m[1]), m[2].strip("* ")
            above = name if depth <= 2 else above
            now = {"no": "", "heading": name, "chapter": above if depth > 2 else "", "page": 0, "lines": []}
            out.append(now)
        elif line.strip():
            if now is None:
                now = {"no": "", "heading": "", "chapter": "", "page": 0, "lines": []}
                out.append(now)
            now["lines"].append(line.strip(" \u3000"))
    return [{**c, "text": "\n".join(c.pop("lines"))} for c in out if c["lines"]]


def _posts(text: str) -> list[dict]:
    """An export of a chat: every message with its day, and what the export says about who is in the channel."""
    lines = text.split("\n")
    if sum(bool(_POST.match(x)) for x in lines) < 3:
        return []
    channel, about, out = "", {}, []
    for line in lines:
        if m := re.match(r"^\s*([#＃][\w\-ぁ-んァ-ヶ一-龥]+)\s*(?:…|:|：|は|-|―)\s*(\S.+)$", line):
            about[m[1]] = m[2]
        if (m := re.match(r"^[\s=\-＝*#]*([#＃][\w\-ぁ-んァ-ヶ一-龥]+)[\s=\-＝*]*$", line)):
            channel = m[1]
        elif m := _POST.match(line):
            out.append({"no": "", "heading": f"{channel} {m[1]} {m[3] or ''}".strip(), "chapter": "", "page": 0, "lines": [], "day": m[1], "context": about.get(channel, "")})
        elif out and line.strip():
            out[-1]["lines"].append(line.strip())
    return [{**c, "text": "\n".join(c.pop("lines"))} for c in out if c["lines"]]


_RULER = re.compile(r"^\s*[-=＝#*─━―_~]{8,}\s*$")


def _board(text: str) -> list[dict]:
    """Notices one below the other, with a line between them, each beginning with its day."""
    blocks, now = [], []
    for line in text.split("\n"):
        if _RULER.match(line):
            blocks.append(now)
            now = []
        else:
            now.append(line)
    blocks = [[x for x in b if x.strip()] for b in [*blocks, now]]
    dated = [b for b in blocks if len(b) >= 2 and _DATE.match(norm(b[0]).strip()) and not any(_MAIL.match(x) for x in b[:5])]
    if len(dated) < 3 or len(dated) < (len([b for b in blocks if b]) - 1) * .6:
        return []
    about = " ".join(x.strip() for x in blocks[0]) if blocks and blocks[0] is not dated[0] else ""
    return [{"no": "", "heading": b[1].strip()[:60], "chapter": "", "page": 0, "text": "\n".join(x.strip() for x in b), "day": _DATE.match(norm(b[0]).strip()).group(), "context": about[:400]} for b in dated]


def _mails(text: str) -> list[str]:
    """Several mails in one file, one below the other: each begins with its own few header lines."""
    lines, starts, last = text.split("\n"), [], -9
    heads = [i for i, line in enumerate(lines) if _MAIL.match(line)]
    for i in heads:
        if i - last > 2:
            starts.append(i)
        last = i
    starts = [s for s in starts if sum(s <= i < s + 7 for i in heads) >= 2 and any(re.match(r"^\s*(?:#+\s*)?[*\-・]?\s*(?:件名|題名|Subject|投稿)", x, re.I) for x in lines[s:s + 7])]
    if len(starts) < 2:
        return []
    return ["\n".join(x for x in lines[a:b] if not re.fullmatch(r"\s*[-=＝―─*_]{3,}\s*", x)).strip() for a, b in zip(starts, [*starts[1:], len(lines)])]


def audience(text: str) -> str:
    """The line that says who gets a mail."""
    return "\n".join(m.group(1) for m in re.finditer(r"(?m)^\s*[*\-・]?\s*(?:宛先|To|写し|CC|配信先|送信先|対象)\s*[:：](.*)$", text, re.I))


def read(doc_id: str, name: str, text: str, source: str = "") -> Paper:
    """A file as text (Markdown headings and tables) -> its units."""
    text = re.sub(r"(?<=\d) 00:00:00(?=\s*\|)", "", text)            # days in Excel come with a time
    if name.lower().endswith((".md", ".txt", ".docx", ".pdf")) and not name.lower().endswith(".csv"):
        text = _tidy(text)
    info = regulation.parse(text, name)
    stem = re.sub(r"\.\w{2,5}$", "", name)
    title = re.sub(r"(?<=[\u3400-\u9fff])[ \u3000]+(?=[\u3400-\u9fff](?:[ \u3000]|$|[（(]))", "", info["title"])
    if len(title) > 40 or name.lower().endswith((".xlsx", ".csv")) or title.startswith(("（", "(", "-", "=")) or title == name:
        title = regulation.base_title(stem) or stem
    draft = bool(_DRAFT.search(stem) or _DRAFT.search(text.strip().split("\n")[0]))
    found, plain = tables(text)
    paper = Paper(doc_id, name, title, info["version"] if len(info["version"]) <= 12 else "", info["effective"], info["revised"], [], draft=draft, source=source)
    mail = len(_MAIL.findall(plain[:1500])) >= 2
    named = " ".join((stem, title))
    base = "rule" if re.search(r"誓約", named) and not re.search(r"取引先|委託先", named) else "contract" if _CONTRACT.search(named) else "notice" if mail or _NOTICE.search(named) and not re.search(r"規程|規則|手順|細則", named) else "record" if _RECORD.search(named) and not re.search(r"規程|規則|細則|方針|基準|手順|要領", named) else \
        "setting" if _SETTING.search(named) and not re.search(r"規程|規則|細則|手順|方針", named) else "rule"
    parsed = regulation.parse(plain, name)["clauses"] if found else info["clauses"]
    if len(re.findall(r"(?m)^#{1,4}\s", plain)) >= 2 and not _ARTICLE.search(plain) and not re.search(r"(?m)^## p\.\d+$", plain):
        parsed = _markdown(plain)
    posts = _posts(plain)
    if posts:
        base, parsed = "notice", posts
    bundle = [] if posts else _mails(plain)
    if not posts and not bundle and (board := _board(plain)):
        base, parsed, posts = "notice", board, board
    lists = {m[1]: m[2] for m in re.finditer(r"(?m)^\s*([\w.+-]+@[\w.-]+)\s*(?:…|:|：|=|＝|→)\s*(.+)$", plain)}         # who is behind a mailing list
    if bundle:
        base, mail, parsed = "notice", True, [{"no": "", "heading": "", "chapter": "", "page": 0, "text": t, "context": " ".join(who for a, who in lists.items() if a in audience(t))} for t in bundle]
    if mail and not bundle and not re.search(r"(?m)^#{1,3}\s", plain):       # one mail is one thing: its date belongs to all of it
        parsed = [{"no": "", "heading": "", "chapter": "", "page": 0, "text": plain.strip()}]
    for c in parsed:
        body = c["text"].strip()
        if not body:
            continue
        said, own = _sentences(body), base
        label = regulation.label(c)
        if mail and not label and (subject := re.search(r"(?m)^\s*[*\-・]?\s*(?:件名|題名|Subject)\s*[:：]\s*(.+)$", body)):
            label = subject[1].strip()[:60]
        if base == "rule":          # a page of a wiki can hold rules, notices and minutes one after the other
            done, rule = sum(k == DONE for _, k in said), sum(k == RULE for _, k in said)
            if days(c["heading"]):              # minutes: every meeting under its own day
                own = "record"
            elif len(_MAIL.findall(body[:400])) >= 2 or _NOTICE.search(c["heading"]) and days(body) and done:
                own = "notice"
            elif _RECORD.search(c["heading"]) and days(body) and done >= rule or done > rule and days(body):
                own = "record"
        when = days(c["day"]) if c.get("day") else days(c["heading"]) or days(body)
        if base == "record" and own == "record" and re.search(r"議事録|会議|定例|メモ", named) and (held := days(plain[:400])):
            when = [min(held)]           # minutes: what is told in them happened on the day of the meeting
        paper.units.append(Unit(doc_id, name, label, body, own, f"{title} {stem} {c['chapter']} {c['heading'] or (label if mail else '')}", day=(min(when) if mail else max(when)) if when and own in ("record", "notice") else None, draft=draft, source=source, sentences=said, context=c.get("context", "")))
    clauses = {c["no"]: c for c in parsed if c["no"]}
    for heading, columns, rows in found:
        if not rows and len(columns) < 2:
            continue
        # 「別表（第11条関係）」 belongs to clause 11, a table under a clause to that clause
        near = next((c for c in parsed if c["heading"] and c["heading"] in heading), None) or (clauses.get(f"第{m[1]}条") if (m := re.search(r"第(\d+)条", norm(heading))) else None)
        about = f" {near['heading']} {near['text'][:160]}" if near else ""
        kind = _table_kind(f"{named} {heading}", columns, rows)
        body = "\n".join(" / ".join(c for c in r if c) for r in [columns, *rows])
        when = [d for r in rows for c in r for d in days(c)]
        paper.units.append(Unit(doc_id, name, heading or title, body, kind, f"{title} {stem} {heading}", columns, rows, max(when) if when and kind == "record" else None, draft, source, []))
        paper.units[-1].context, paper.units[-1].ruled = about, base == "rule" and not name.lower().endswith((".xlsx", ".csv"))
    for u in paper.units:
        if re.search(r"適用(?:範囲|対象)|対象者|定義|適用を受ける", u.label + u.head) or re.search(r"(?:本|この)(?:規程|規則|細則|方針|基準|ルール|手順|要領|マニュアル|ガイドライン)[^。\n]{0,30}(?:適用|対象)", u.text) or re.match(r"第?1(?:条|[. ]|$)", u.label) and re.search(r"派遣|出向", u.text):
            paper.people += "\n" + u.text
    return paper


_HOLE = re.compile(r"^[（(]?(?:調査中|確認中|検討中|未(?!満|婚|成年).{0,8}|不明.{0,8}|追って.{0,8}|後日.{0,8}|まだ.{0,8}|要(?:確認|調査|記入).{0,6}|空欄|分からない|わからない|[?？]+)[）)]?$")


def filled(value: str) -> bool:
    value = norm(value).strip()
    return value.lower() not in BLANK and not _HOLE.match(value)
