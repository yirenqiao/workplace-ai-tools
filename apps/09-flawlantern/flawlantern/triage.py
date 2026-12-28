"""Sorts the alerts of a scanner: proved, probably real, a false alarm, a remark, or "a person has to look".

A scanner reports whatever looks like a weak point. What it saw is in its report: the request, the answer, the piece it stumbled over. These
rules read that again and ask the question a tester would ask: did the answer really give something away? Every decision carries the reason and
the words of the answer it rests on. No language model takes part, and what no rule can decide is never thrown away: it stays "unsure".
"""
from __future__ import annotations

import html
import ipaddress
import re
from dataclasses import dataclass, field
from html.parser import HTMLParser
from urllib.parse import parse_qsl, unquote, unquote_plus, urljoin, urlsplit

from .kinds import NOTICES, kind_of

VERDICTS = ("sure", "likely", "unsure", "false", "notice")


@dataclass
class Case:
    """One place where the scanner raised one alert."""
    plugin: str
    ref: str
    name: str
    risk: int
    confidence: int
    cwe: str
    method: str
    uri: str
    param: str = ""
    attack: str = ""
    evidence: str = ""
    other: str = ""
    request: str = ""
    sent: str = ""
    status: int = 0
    headers: list = field(default_factory=list)          # [(name in small letters, value)]
    body: str = ""
    id: str = ""

    def head(self, name: str) -> str:
        return next((v for k, v in self.headers if k == name), "")

    @property
    def type(self) -> str:
        return self.head("content-type").split(";")[0].strip().lower()

    @property
    def path(self) -> str:
        return unquote(urlsplit(self.uri).path) or "/"

    @property
    def page(self) -> bool:
        """Would a browser show it as a page?"""
        return self.type in ("text/html", "application/xhtml+xml") or not self.type and bool(re.match(r"\s*<(?:!doctype html|html)", self.body, re.I))


@dataclass
class Verdict:
    verdict: str
    reason: str
    params: dict = field(default_factory=dict)
    quote: str = ""


def _v(verdict: str, reason: str, quote: str = "", **params) -> Verdict:
    return Verdict(verdict, reason, params, quote.strip()[:400])


# ---------------------------------------------------------------- reading an answer
class _Nodes(HTMLParser):
    """The texts of a page, each with the tags around it."""
    VOID = {"br", "img", "input", "meta", "link", "hr", "source", "wbr", "area", "base", "col", "embed", "track", "param"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.open, self.texts = [], []

    def handle_starttag(self, tag, attrs):
        if tag not in self.VOID:
            self.open.append(tag)

    def handle_endtag(self, tag):
        if tag in self.open:
            while self.open.pop() != tag:
                pass

    def handle_data(self, data):
        if data.strip():
            self.texts.append((data, tuple(self.open)))


def nodes(body: str) -> list[tuple[str, tuple]]:
    p = _Nodes()
    try:
        p.feed(body[:300_000])
        p.close()
    except (AssertionError, ValueError):
        pass
    return p.texts


_JA = re.compile(r"[ぁ-んァ-ヶ一-龠]")
_WORD = re.compile(r"[A-Za-z][a-z]+(?:['’][a-z]+)?|\b[aI]\b")
# English error messages are English sentences too. These words come from somebody who writes about an error, or about something else altogether.
_WRITER = re.compile(r"(?i)\b(?:we|our|us|i|my|you(?:['’]\w+)?|they|their|he|she|means?|meant|meaning|appears?|appeared|shown?|shows|says?|said|reads?|saw|seen|see|messages?|fixed|resolved|corrected|if|when|whenever|because|please|example|instance|such|lesson|tutorial|guide|article|chapter|learn\w*|explain\w*|how|what|why|which|who|customers?|members?|students?|visitors?|staff|readers?|called|often|usually|sometimes|should|might|would|will|about|after|before|then|also|don['’]t|today|yesterday|week)\b")
# what counts for nobody: the rest of a message that a database always says in the same words, up to the end of what it quotes, and the lines of a list of users
_TAIL = re.compile(r"(?i);? ?(?:check|see) the manual that corresponds to your \w+ server version(?: for the right syntax to use)?(?: near [^<]*?(?: at line \d+|$))?|syntax error or access violation[^.<]*|supplied argument is not a valid[^.<]*|\S*:/[\w/.-]+")
_TEACHER = re.compile(r"(?i)\b(?:this|the|that) (?:error|message) (?:means|appears|comes|tells|says)|\berror means|\b(?:lesson|tutorial|exercise|chapter|article|how to (?:fix|read|avoid)|for example|error codes?)\b")
_MACHINE = re.compile(r"(?i)stack ?trace|traceback|\b(?:on|at) line \d+|line \d+, (?:position|column)|no such file|exception in|\bexception\b.{0,30}:|fatal error|parse error|warning</b>|(?:/[\w.-]+){2,}\.\w{2,4}\b|[A-Z]:\\[\w\\ .-]+|\bselect\b.{1,80}\bfrom\b|\bat [\w$]+(?:\.[\w$<>]+)+\(|#\d+ [\w/\\{]")


def around(text: str, piece: str, n: int = 90) -> str:
    """The piece with the words next to it, exactly as they stand there."""
    at = text.find(piece) if piece else -1
    return text[max(0, at - n):at + len(piece) + n].strip() if at >= 0 else ""


def _for_readers(text: str, words: int, writers: int, signs: int) -> bool:
    """Is this written by a person for persons? English: enough words, enough of them those of a writer, and nothing that only a program says. Japanese: enough signs."""
    if len(_JA.findall(text)) >= signs:
        return True
    text = _TAIL.sub(" ", text)
    return not _MACHINE.search(text) and len(_WORD.findall(text)) >= words and len({w.lower() for w in _WRITER.findall(text)}) >= writers


def told(c: Case, piece: str) -> bool:
    """Is the piece part of something written for readers (an article, a manual, a forum), and not an error of the program?"""
    if not c.page or c.status >= 400 or not piece:
        return False
    at, data = c.body.find(piece), bool(_DB.search(piece))
    if at >= 0 and (re.search(r"(?i)(?:error|failed|failure|warning|exception|went wrong|(?:could|can)(?:not|n['’]t| not)|unable|sorry|失敗|エラー|できません)[^.。<“\"]{0,40}[:：]\s*$", c.body[max(0, at - 70):at]) or c.attack and len(c.attack) > 3 and c.attack in html.unescape(c.body[at:at + 400])):
        return False          # the program speaks here, about what was just sent
    quoted = at >= 0 and re.search(r"[“‘\"「][^”’\"「」]{0,50}$", html.unescape(re.sub(r"<[^<>]*>", "", c.body[max(0, at - 60):at])))
    for text, tags in nodes(c.body):
        if piece not in text or {"script", "style"} & set(tags):
            continue
        if data and not quoted and re.search(r"(?i)\bsorry\b|\boops\b|went wrong|try again|\bplease (?:contact|tell|call|report|let)\b|technical (?:problem|difficult|fault)|\bour (?:team|engineers|developers|web ?master|it)\b", text):
            return False          # an apology with the message of the database behind it
        rest = text.replace(piece, " ")
        if {"code", "blockquote", "q", "article", "kbd"} & set(tags) or _for_readers(rest, 8, 2, 12) or _for_readers(rest, 16, 1, 12):
            return True
    near = around(html.unescape(re.sub(r"<[^>]+>", " ", c.body)), piece, 160).replace(piece, " ")
    return not re.search(r"(?i)stack ?trace|traceback|on line \d+|exception in|fatal error", near) and _for_readers(near, 25, 3, 60) and (not data or bool(quoted or _JA.search(near) or _TEACHER.search(near)))


_INSIDE = re.compile(r"(?i)Traceback \(most recent call last\)|<h[1-4]>\s*Traceback\b|(?:Django|Python) Version:|Exception Location:|Werkzeug Debugger|File \"[^\"]+\", line \d+|\bat [\w$.<>]+\([\w$]+\.(?:java|kt|scala):\d+\)|\bat [\w.<>`]+\([^)]*\) in [A-Z]:\\[^:]+:line \d+|\bat (?:[\w.<>]+ )?\(?(?:/|[A-Z]:\\)[^\s:)]+\.[cm]?[jt]s:\d+(?::\d+)?\)?"
                     r"|(?:in|at) (?:/[\w.-]+){2,}\.(?:php|phtml|inc)(?:\(\d+\)|:\d+| on line)|on line (?:<b>)?\d+|(?:/[\w.-]+){2,}\.rb:\d+:in|[\w.]+\.(?:rb|py|go):\d+\b|(?:System|Microsoft|javax?|org|com)\.[\w.]+(?:Exception|Error)\b|\b(?:PDO|mysqli_sql_|Runtime|NullPointer|Illegal\w+|ArgumentException|Type)\w*(?:Exception|Error)\b.{0,80}(?:/|\\)[\w.-]+")
_DB = re.compile(r"(?i)SQLSTATE\[?\w+|ORA-\d{5}|You have an error in your SQL syntax|unclosed quotation mark|sqlite3?\.(?:Operational|Programming|Integrity)?(?:Error|Exception)|SQLITE_ERROR|near \"[^\"]*\": syntax error|psycopg2?\.|PG::\w+Error|PSQLException|syntax error at or near|unterminated quoted string"
                 r"|com\.mysql\.\w+|MySQLSyntaxErrorException|mysql_fetch_|mysqli?_(?:query|num_rows)|valid MySQL result|SqlException|System\.Data\.(?:SqlClient|OleDb)|Microsoft (?:OLE DB|JET Database)|ODBC (?:SQL Server|Microsoft Access) Driver|SQL Server.{0,40}Driver|SQLServerException|DB2 SQL error|SequelizeDatabaseError|ActiveRecord::StatementInvalid|quoted string not properly terminated|Dynamic SQL Error")
_REFUSED = re.compile(r"(?i)\b(?:please )?(?:enter|provide|supply|choose|select|use|type)(?: in)? (?:a |an |your |only |the )?(?:valid|correct|whole number|numbers?\b|digits|letters)|(?:is|are|was) (?:not (?:a |an )?(?:valid|recognised|recognized|allowed|permitted|accepted)|invalid)|(?:not allowed|illegal|unexpected|forbidden|unsupported) (?:characters?|symbols?|values?|input)|(?:characters?|symbols?|values?) (?:(?:is|are) )?(?:not allowed|not permitted)|(?:numbers|letters|digits)(?:, [\w ]+)? only|only (?:numbers|letters|digits)|(?:could|can)(?:not| not|n['’]t) (?:process|accept|understand) (?:your|this|the|that)|(?:does|do)(?: not|n['’]t) look like an? |\bunrecogni[sz]ed\b|not an? (?:valid|recogni[sz]ed) \w+|wrong format|(?:has been|was) (?:blocked|rejected|refused)|\bbad request\b|(?:problem|wrong) with (?:the |your )(?:\w+ )?(?:answers?|input|information|entry|value|reference)"
                      r"|入力(?:内容|値|形式)?(?:に|が|を)[^<。]{0,20}(?:誤り|不正|正しく|確認)|正しく(?:入力|指定)|(?:半角|数字)[^<。]{0,12}(?:で|のみ)[^<。]{0,8}(?:入力|指定)|使用できない文字|不正な(?:リクエスト|文字|入力|値|アクセス|パラメータ)|無効な(?:値|文字|リクエスト)|形式が(?:正しく|違)|アクセスが(?:拒否|遮断|ブロック)|ブロックされ|\binvalid[ _](?:\w+ )?(?:value|input|parameter|request|format|character|date|number|reference|code|postcode|search|id\b)|validation (?:error|failed)|(?:must|should) be (?:a|an|of|in|between|at least|at most|numeric|(?:one|two|three|four|five|six|\d+) (?:letters|digits|numbers|characters))\b|request (?:blocked|rejected)|access denied|web application firewall|\bWAF\b|\"errors?\"\s*:\s*[\[{\"]")
_MISSING = r"404|not found|(?:can(?:not|['’]?t| not)|could(?: not|n['’]t)) (?:be )?f(?:i|ou)nd|does(?: not|n['’]t) exist|no longer (?:exists?|available|here|on)|(?:page|site) (?:is )?(?:missing|(?:un|not )available|has moved)|\boops\b|nothing (?:is )?here|coming soon|under construction|"
_GONE = re.compile(r"(?i)<title>[^<]*(?:" + _MISSING + r"見つかりません|見つかりませんでした|存在しません|準備中|お探しのページ|ログイン|サインイン|log ?in|sign ?in|エラー|error)[^<]*</title>|<h[12][^>]*>[^<]*(?:" + _MISSING + r"見つかりません|見つかりませんでした|存在しません|準備中|お探しのページ)[^<]*</h[12]>|お探しのページは")
_PERSON = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+|(?<![\w.,-])(?:\+44[ -]?(?:\(0\))?|\(?0)[1-9](?:\d{3}\)?[ -]?\d{3}[ -]?\d{3}|\d\d\)?[ -]?\d{3}[ -]?\d{4}|\d\)?[ -]?\d{4}[ -]?\d{4})(?![\w,-]|\.\d)|\b[A-Z]{1,2}\d[A-Z\d]? \d[A-Z]{2}\b|(?<!\d)0\d{1,3}-\d{2,4}-\d{4}(?!\d)|〒\s*\d{3}-\d{4}|\"(?:tel|(?:tele)?phone\w*|mobile\w*|e?mail\w*|address\w*|postcode|birthday|birth|dob|date_?of_?birth|(?:first|last|full)_?name|surname|nhs_?number|氏名|住所)\"\s*:", re.I)
_FILES = re.compile(r"root:[^:\n]{0,40}:0:0:|\[(?:fonts|extensions|mci extensions|boot loader)\]|<web-app[\s>]|uid=\d+\([\w-]+\) gid=\d+")


def _shown(c: Case, piece: str) -> str:
    return around(c.body, piece).lstrip("~^ \n") or piece          # Python underlines the place in a line of its own


# ---------------------------------------------------------------- one rule for each kind
def _took(c: Case) -> tuple[float, float] | None:
    """[with the attack, without it] in milliseconds, out of the remark of ZAP about time."""
    n = [float(x.replace(",", "")) for x in re.findall(r"(?:took|tak(?:e|es|ing|en))\s*\[?\s*([\d,]{2,9})\s*\]?\s*(?:milliseconds|ms)", c.other)]
    return (n[0], n[1]) if len(n) >= 2 else None


def _timed(c: Case) -> Verdict | None:
    if not re.search(r"(?i)sleep|waitfor|benchmark|delay|randomblob|timeout|ping -|dbms_pipe", c.attack) and "millisecond" not in c.other:
        return None
    if c.status in (429, 502, 503, 504):
        return _v("false", "busy", str(c.status), status=c.status)
    took = _took(c)
    if not took:
        return _v("unsure", "only_time")
    slow, usual = took
    if usual >= .6 * slow:
        return _v("false", "always_slow", around(c.other, "took"), slow=round(slow), usual=round(usual))
    return _v("likely", "waited", around(c.other, "took"), slow=round(slow), usual=round(usual)) if slow >= 4000 and usual < 1500 else _v("unsure", "only_time", around(c.other, "took"))


def _sqli(c: Case) -> Verdict:
    m = _DB.search(c.body)
    if m:
        whole = re.search(r"invalid input syntax for (?:type )?\w+: \"([^\n]*)\"", html.unescape(c.body))
        if whole and c.attack and c.attack in whole[1]:
            return _v("false", "taken_as_a_value", around(html.unescape(c.body), whole[0]))
        if told(c, m[0]):
            return _v("false", "article", _shown(c, m[0]))
        away = re.search(r"(?i)login failed for user|access denied for user|cannot open database|can(?:'|&#0?39;|’)t connect to|could not connect|connection (?:refused|timed out)|too many connections|does not exist or access denied|no such host", around(c.body, m[0], 300))
        if away:
            return _v("false", "db_away", _shown(c, away[0]))
        return _v("sure", "db_error", _shown(c, m[0]))
    if (m := re.search(r"(?i)syntax error in tsquery|no operand in tsquery", c.body)):          # the full-text search of PostgreSQL complains about the words, after they arrived in one piece
        return _v("false", "taken_as_a_value", _shown(c, m[0]))
    if c.status in (401, 403):
        return _v("false", "refused", str(c.status), status=c.status)
    if (t := _timed(c)):
        return t
    if c.status in (400, 401, 403, 404, 405, 406, 422, 429) or (r := _REFUSED.search(c.body)):
        return _v("false", "refused", _shown(c, r[0]) if c.status < 400 and r else str(c.status), status=c.status)
    if c.status >= 500:
        return _v("unsure", "fell_over", c.evidence or str(c.status), status=c.status)
    if 300 <= c.status < 400:
        return _v("unsure", "no_proof")
    if re.search(r"(?i)successfully manipulated|boolean condition", c.other):
        nothing = re.search(r"(?i)(?<![\d.,£])0(?:</\w+>)? (?:\w+ ?){1,2}(?:<[^>]+>)*\s*(?:match|found)|\b(?:found|showing|of) 0\b|\bfound nothing\b|\bthere (?:is|are) (?:no|nothing) (?:\w+ ){0,3}(?:with|matching|called|named|under|like)\b|\bdo(?:es)?(?: not|n['’]t) (?:have|know) (?:a|an|any)\b|(?<![\d.,£])0(?:</\w+>)?\s*(?:件|名|(?:\w+ )?(?:results?|match(?:es)?|items?|records?|entries|found)\b)|\bno (?:\w+ ){0,3}(?:results?|match(?:es|ing)?|found|records?|entries)\b|\bnothing (?:was )?(?:found|match\w+)|(?:did|does) not match any|(?:could|did)(?: not|n['’]t) find any\w*|returned (?:no|nothing)|該当[^<。]{0,24}(?:ありません|ございません|なし)|見つかりません", c.body)
        if nothing and re.search(r"(?i)\band\b\s*['\"(]*\s*(\w+)['\"]*\s*=\s*['\"]*\1", c.attack):
            return _v("false", "finds_nothing", _shown(c, nothing[0]))
        return _v("likely", "answer_changed", around(c.other, "boolean") or c.other[:160]) if c.confidence >= 2 else _v("unsure", "answer_changed", c.other[:160])
    if (m := re.fullmatch(r"(\d{1,6})([-+*/])(\d{1,4})", c.attack.strip())) and "replicated" in c.other:          # 14-2 gives the same page as 12: did the database do the sum?
        a, b = int(m[1]), int(m[3])
        result = {"-": a - b, "+": a + b, "*": a * b, "/": a // b if b else 0}[m[2]]
        shown = next((x for x, tags in nodes(c.body) if m[0] in x and not {"script", "style"} & set(tags)), "")
        if shown:
            return _v("false", "taken_as_a_value", shown)
        if (n := re.search(rf"(?<![\d.]){result}(?![\d.]\d|\d)", re.sub(r"(?is)<head\b.*?</head>", lambda x: " " * len(x[0]), c.body))):
            return _v("likely", "sum_was_done", c.body[max(0, n.start() - 60):n.end() + 60], sum=m[0], n=result)
    return _v("unsure", "no_proof")


def _context(body: str, at: int) -> str:
    """Where in the page a piece of text stands."""
    before = body[:at]
    if before.rfind("<!--") > before.rfind("-->"):
        return "comment"
    for tag in ("textarea", "title", "noscript", "xmp", "template", "script", "style"):
        opened = max((m.start() for m in re.finditer(rf"<{tag}[\s>]", before, re.I)), default=-1)
        if opened > before.lower().rfind(f"</{tag}"):
            return tag
    lt, gt = before.rfind("<"), before.rfind(">")
    if lt > gt and re.match(r"<[a-zA-Z/]", before[lt:lt + 2] + "  "):
        inside = before[lt:]
        quotes = re.search(r"=\s*(['\"])(?:(?!\1).)*$", inside, re.S)
        return "attribute" + (quotes[1] if quotes else "")
    return "text"


def _xss(c: Case) -> Verdict:
    if c.plugin == "10031":
        return _v("notice", "just_a_remark")
    if c.plugin == "40026":          # a real browser ran it
        return _v("likely", "ran_in_browser", c.attack)
    if 300 <= c.status < 400:
        return _v("false", "not_shown", str(c.status), status=c.status)
    piece = next((p for p in (c.evidence, c.attack, unquote_plus(c.attack)) if p and p in c.body), "")
    if not c.page:
        return _v("false", "no_page", c.head("content-type"), type=c.type or "–")
    if not piece:
        safe = next((s for p in (c.attack, c.evidence) if p for s in (html.escape(p), html.escape(p, False), html.escape(p).replace("&#x27;", "&#39;"), p.replace("<", "&lt;").replace(">", "&gt;"), p.replace("<", "\\u003c").replace(">", "\\u003e"), p.replace("<", "\\u003C").replace(">", "\\u003E")) if s != p and s in c.body), "")
        if safe:
            return _v("false", "made_harmless", _shown(c, safe))
        return _v("unsure", "no_proof")
    results = []
    for m in re.finditer(re.escape(piece), c.body):
        where, before = _context(c.body, m.start()), c.body[max(0, m.start() - 2):m.start()]
        low = piece.lower()
        if where in ("textarea", "title", "noscript", "xmp", "template"):
            live = f"</{where}" in low
        elif where == "comment":
            live = "-->" in low
        elif where == "script":
            q = next((x for x in piece if x in "'\"`"), "")
            inside = re.search(r"type\s*=\s*['\"]?application/(?:ld\+)?json", c.body[:m.start()].rpartition("<script")[2], re.I)
            cut = re.search(r"(?:\\u00(?:27|22)|\\x(?:27|22)|\\['\"]|&quot;|&#0?39;|&#x27;)$", c.body[max(0, m.start() - 6):m.start()])          # the quote in front was made harmless
            live = "</script" in low or not cut and ( not inside and bool(q) and not before.endswith("\\") and f"\\{q}" not in piece or not inside and not q and "alert" in low)
        elif where == "style":
            live = "</style" in low
        elif where.startswith("attribute"):
            q = where[9:]
            live = q in piece if q else True
            live = live or bool(re.search(r"(?i)(?:href|src|action|formaction)\s*=\s*['\"]?$", c.body[max(0, m.start() - 20):m.start()]) and re.match(r"\s*(?:javascript|data):", piece, re.I))
        else:
            live = bool(re.search(r"<\s*/?[a-z!]", piece, re.I))
        results.append((live, where, m.start()))
    live = [r for r in results if r[0]]
    if not live:
        return _v("false", "only_text", c.body[max(0, results[0][2] - 60):results[0][2] + len(piece) + 40], where=results[0][1].rstrip("'\""))
    quote = c.body[max(0, live[0][2] - 60):live[0][2] + len(piece) + 40]
    policy = c.head("content-security-policy")
    if policy and re.search(r"script-src|default-src", policy) and "unsafe-inline" not in (re.search(r"script-src[^;]*", policy) or re.search(r"default-src[^;]*", policy))[0]:
        return _v("likely", "runs_but_policy", quote)
    return _v("sure", "came_back_alive", quote)


def _file(c: Case) -> Verdict:
    sum_ = re.search(r"(\d{2,6})\s*\*\s*(\d{2,6})", c.attack)
    product = str(int(sum_[1]) * int(sum_[2])) if sum_ else ""
    if product and product in c.body:
        return _v("sure", "calculated", _shown(c, product), n=product)
    m = _FILES.search(c.body)
    if (c.evidence.startswith("[") or m and m[0].startswith("[")) and not re.search(r"(?m)^\[[\w .]+\]\s*\n(?:\s*[;\[][^\n]*\n)*\s*[\w.]+\s*=|16-bit app", c.body):          # an ini file of Windows is more than its headings
        return _v("false", "article", _shown(c, c.evidence or m[0]))
    if m:
        return _v("false", "article", _shown(c, m[0])) if told(c, m[0]) else _v("sure", "file_read", _shown(c, m[0]))
    if (t := _timed(c)):
        return t
    if 300 <= c.status < 500:
        return _v("false", "refused", str(c.status), status=c.status)
    if re.search(r"^\s*(?:<\?php|<%@|import java|package [\w.]+;|using System;)", c.body):
        return _v("sure", "source_shown", c.body[:160])
    if c.status >= 500:
        return _v("unsure", "fell_over", str(c.status), status=c.status)
    if c.evidence and c.evidence in c.body:
        if c.evidence in c.attack or c.evidence in unquote_plus(c.attack):
            return _v("false", "own_words", _shown(c, c.evidence))
        return _v("false", "article", _shown(c, c.evidence)) if told(c, c.evidence) and not re.fullmatch(r"\d{5,}", c.evidence) else _v("likely", "result_shown", _shown(c, c.evidence))
    if c.page or _REFUSED.search(c.body):
        return _v("false", "usual_page", (re.search(r"<title>[^<]*</title>", c.body, re.I) or [""])[0])
    return _v("unsure", "no_proof")


def _site(host: str) -> str:
    """www.shop.co.uk -> shop.co.uk, www.example.com -> example.com: what belongs to one owner."""
    parts = host.lower().split(".")
    return host if parts[-1].isdigit() else ".".join(parts[-3 if re.fullmatch(r"(?:ac|co|com|go|gov|ltd|me|ne|net|nhs|or|org|plc|police|sch)\.[a-z]{2}", ".".join(parts[-2:])) else -2:])


def _redirect(c: Case) -> Verdict:
    host = urlsplit(c.uri).hostname or ""
    target = c.head("location")
    if 300 <= c.status < 400:
        to = urlsplit(urljoin(c.uri, target)).hostname or ""
        return _v("false", "stays_home", f"Location: {target}") if _site(to) == _site(host) or not target else _v("sure", "leads_away", f"Location: {target}")
    wanted = c.evidence or c.attack
    refresh = c.head("refresh")
    m = re.search(r"(?i)<meta[^>]+http-equiv=['\"]?refresh[^>]+url=\s*['\"]?([^'\">\s]+)", c.body)
    to = m[1] if m else refresh.lower().partition("url=")[2]
    if to:
        out = urlsplit(urljoin(c.uri, html.unescape(to))).hostname
        return _v("sure", "leads_away", m[0] if m else refresh) if out and out != host else _v("false", "stays_home", m[0] if m else refresh)
    if wanted and (m := re.search(r"(?i)location(?:\.href)?\s*(?:=|\.(?:replace|assign)\()\s*['\"]" + re.escape(wanted[:200]), c.body)):
        return _v("sure", "leads_away", m[0])
    return _v("false", "not_followed", _shown(c, wanted) if wanted in c.body else str(c.status))


_LOOKS = ((r"\.env(?:\.[\w-]+)?$", r"(?m)^\s*(?:export )?[A-Z][A-Z0-9_]{2,}\s*=\s*\S"), (r"\.git/config$", r"\[core\]"), (r"\.git/HEAD$", r"^ref: refs/|^[0-9a-f]{40}"), (r"\.git/index$", r"^DIRC"), (r"\.svn/|/entries$", r"(?m)^dir$|svn"), (r"\.(?:sql|dump)(?:\.\w+)?$", r"(?i)\b(?:INSERT INTO|CREATE TABLE|DROP TABLE|-- MySQL dump|PGDMP)\b"),
          (r"\.htaccess$|\.htpasswd$", r"(?i)Rewrite(?:Engine|Rule)|AuthType|Require |<IfModule|Order (?:allow|deny)|^\w+:\$"), (r"phpinfo|info\.php|/i\.php|test\.php", r"PHP Version|phpinfo\(\)"), (r"server-status", r"Apache (?:Server )?Status|Server uptime"), (r"server-info", r"Apache Server Information"), (r"\.DS_Store$", r"Bud1"),
          (r"wp-config", r"DB_(?:PASSWORD|NAME)"), (r"id_rsa|\.pem$|\.key$", r"BEGIN [A-Z ]*PRIVATE KEY"), (r"web\.config", r"<configuration"), (r"elmah", r"Error Log for"), (r"trace\.axd", r"(?i)application trace|requests to this application"), (r"(?:composer|package)(?:-lock)?\.json$|composer\.lock$", r"\"(?:require|dependencies|packages|name)\""),
          (r"\.(?:zip|jar|war)$", r"^PK"), (r"\.(?:tar\.gz|tgz|gz)$", r"^\x1f"), (r"actuator", r"\"(?:_links|propertySources|beans|status|contexts)\""), (r"WEB-INF", r"<web-app|\.class|<\?xml"), (r"\.(?:ya?ml)$", r"(?m)^\s*[\w-]+:\s"), (r"\.(?:ini|conf|cfg|properties)$", r"(?m)^\s*[\w.-]+\s*=|^\[\w+\]"), (r"\.log$", r"(?m)^\[?\d{4}-\d\d-\d\d|\bERROR\b|\bINFO\b"), (r"adminer|phpmyadmin", r"(?i)adminer|phpmyadmin"))
_EMPTY = re.compile(r"(?im)^\s*[A-Z_0-9]+\s*=\s*(?:|['\"]{2}|your[_-].*|change[_-]?me|xxx+|example.*|localhost|true|false|local|\d{1,5}|null)\s*$")


def _leftover(c: Case) -> Verdict:
    if c.plugin == "10099":
        at = c.body.find(c.evidence) if c.evidence else -1
        if c.page and at >= 0 and (_context(c.body, at) == "textarea" or re.search(r"(?i)<(?:pre|code)\b[^>]*>(?:(?!</(?:pre|code)).)*$", c.body[:at], re.S)):
            return _v("false", "article", c.body[max(0, at - 60):at + 160])
        return _v("false", "article", _shown(c, c.evidence)) if told(c, c.evidence) else _v("likely", "source_shown", _shown(c, c.evidence))
    if c.status in (401, 403, 404, 405, 410) or 300 <= c.status < 400:
        return _v("false", "cannot_read", str(c.status), status=c.status)
    if c.status >= 500 or not c.status:
        return _v("unsure", "fell_over", str(c.status), status=c.status)
    if not c.body.strip():
        return _v("false", "empty")
    path = c.path
    for ending, content in _LOOKS:
        if re.search(ending, path, re.I):
            m = re.search(content, c.body)
            if not m:
                break
            if "env" in ending:
                rows = [x for x in c.body.splitlines() if re.match(r"\s*[A-Z][A-Z0-9_]+\s*=", x)]
                if rows and all(_EMPTY.match(x) for x in rows):
                    return _v("unsure", "only_a_pattern", "\n".join(rows[:3]))
            if "actuator" in ending and re.fullmatch(r"\s*\{\s*\"status\"\s*:\s*\"\w+\"\s*\}\s*", c.body):
                return _v("notice", "only_status", c.body[:120])
            return _v("sure", "file_there", around(c.body, m[0], 120) or m[0])
    if c.page:
        if _GONE.search(c.body):
            return _v("false", "soft_404", (_GONE.search(c.body) or [""])[0], path=path)
        if re.search(r"\.(?:html?|php|aspx?|jsp)[~.\w]*$|/$", path) and re.search(r"<\?php|<%@", c.body):
            return _v("sure", "source_shown", _shown(c, "<?php"))
        if re.search(r"\.(?:php|aspx?|jsp|cgi)/", path):          # what comes after the program in the address is only handed to it
            return _v("false", "usual_page", (re.search(r"<title>[^<]*</title>", c.body, re.I) or [""])[0])
        if re.search(r"\.(?:bak|old|orig|backup|copy|swp|save|\d)$|~$|(?:Copy|コピー)", path):
            return _v("likely", "old_page", (re.search(r"<title>[^<]*</title>", c.body, re.I) or [""])[0])
        return _v("false", "soft_404", (re.search(r"<title>[^<]*</title>", c.body, re.I) or [c.body[:100]])[0], path=path)
    if _STATIC.match(c.type) or re.search(r"(?i)\.css\b", path):
        return _v("false", "public_anyway", c.body[:120])
    return _v("likely", "file_there", c.body[:200])


def _listing(c: Case) -> Verdict:
    m = re.search(r"(?i)<title>\s*(?:Index of|Directory listing for) /[^\s<]*\s*</title>|<title>[^<]{0,80} - /[^\s<]*</title>|<h[12]>\s*(?:Index of|Directory listing for) /[^\s<]*\s*</h[12]>|\[To Parent Directory\]|<pre><a href=\"\?C=N", c.body)
    if not m or c.status != 200:
        return _v("false", "usual_page", (re.search(r"<title>[^<]*</title>", c.body, re.I) or [str(c.status)])[0])
    names = [n for n in re.findall(r"(?i)<a href=\"([^\"?#]+)\"", c.body) if not n.startswith(("..", "/", "http"))]
    if names and all(re.search(r"(?i)\.(?:css|js|png|jpe?g|gif|svg|woff2?|ico|webp|map)$", n) for n in names):
        return _v("likely", "list_of_pictures", m[0])
    return _v("sure", "list_shown", around(c.body, m[0], 200), n=len(names))


def _error(c: Case) -> Verdict:
    m = _INSIDE.search(c.body) or _DB.search(c.body)
    if c.plugin == "10056":
        return _v("likely", "inside_shown", f"{c.param}: {c.evidence}")
    if m:
        if told(c, c.evidence if c.evidence in c.body else m[0]) or told(c, m[0]):
            return _v("false", "article", _shown(c, c.evidence or m[0]))
        return _v("sure", "inside_shown", _shown(c, m[0]))
    if c.evidence and told(c, c.evidence):
        return _v("false", "article", _shown(c, c.evidence))
    if c.status in (400, 404, 422) or c.status >= 500 or _REFUSED.search(c.body):
        return _v("false", "says_nothing", _shown(c, c.evidence) if c.evidence in c.body else str(c.status))
    if re.search(r"(?i)<b>(?:warning|notice|fatal error|parse error|deprecated)</b>\s*:", c.body):
        return _v("sure", "inside_shown", _shown(c, c.evidence))
    if {"script"} & {t for text, tags in nodes(c.body) if c.evidence and c.evidence in text for t in tags} or c.type in ("application/javascript", "text/javascript"):
        return _v("false", "part_of_program", _shown(c, c.evidence))
    return _v("unsure", "no_proof", _shown(c, c.evidence))


_SECRET = re.compile(r"(?i)(?:pass(?:word|wd)?|pwd|パスワード|secret|token|api[_-]?key|鍵)\s*(?:は|is (?!required|not|too|wrong|needed|optional|set|checked|stored|hashed|sent|empty|valid|invalid|correct)|[:=：])\s*['\"]?[^\s'\"<]{4,}|(?:https?://)(?:10\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.|[\w.-]*(?:internal|intra|local|staging|stg|dev)[\w.-]*)[^\s<]*|\btest (?:account|user|login|card|member|customer|patient)\b|\bPIN\s*(?:is|[:=])?\s*\d{4}|テスト(?:用)?(?:アカウント|ID|ユーザ)|(?:アカウント|account|ユーザー?|user|login|ID)\s*[:：=は]?\s*[\w.@-]{3,}\s*[/／,、]\s*(?=\S*\d)[\w!-]{4,}")


def _inside(c: Case) -> Verdict:
    piece = c.evidence
    if c.plugin == "2":
        try:
            private = ipaddress.ip_address(piece.split(":")[0]).is_private
        except ValueError:
            m = re.search(r"\b(?:10|172|192)(?:\.\d{1,3}){3}\b", piece)
            private = bool(m)
        near = around(c.body, piece, 40)
        if not private or re.search(r"(?i)(?:(?<![a-z])ver(?:sion|\.)?|バージョン|(?<![a-z])v)\s*[:：=]?\s*['\"]?" + re.escape(piece), near) or re.search(re.escape(piece) + r"\.\d|\d\." + re.escape(piece), c.body):
            return _v("false", "other_number", near)
        if any(piece in v for _, v in c.headers):
            return _v("sure", "inside_address", next(f"{k}: {v}" for k, v in c.headers if piece in v))
        return _v("false", "article", near) if told(c, piece) else _v("likely", "inside_address", around(c.body, piece))
    if c.plugin == "10096":
        return _v("false", "other_number", around(c.body, piece, 40)) if re.search(r"[?&]\w*=" + re.escape(piece) + r"|\." + re.escape(piece) + r"|" + re.escape(piece) + r"\.\d|(?:id|番号|no|number|ref(?:erence)?|code)\W{0,4}" + re.escape(piece), c.body, re.I) else _v("notice", "just_a_remark", around(c.body, piece, 40))
    if c.plugin == "10027":
        whole = " ".join([c.other, around(c.body, piece, 200) if c.type not in ("application/javascript", "text/javascript") else around(c.body, piece, 60)])
        comments = " ".join(m[0] for m in re.finditer(r"<!--.*?-->|/\*.*?\*/|(?<!:)//[^\n]*", c.body, re.S) if piece.lower() in m[0].lower()) or whole
        m = _SECRET.search(comments)
        return _v("likely", "comment_tells", around(comments, m[0], 60)) if m else _v("notice", "just_a_remark", around(comments, piece, 60))
    if c.plugin in ("10039", "10052"):
        return _v("likely", "inside_address", f"{c.param}: {piece}")
    return _v("notice", "just_a_remark", _shown(c, piece))


def _luhn(digits: str) -> bool:
    return sum(sum(divmod(int(d) * (2 if i % 2 else 1), 10)) for i, d in enumerate(reversed(digits))) % 10 == 0


def _personal(c: Case) -> Verdict:
    if c.plugin == "10050":          # a store in the middle hands the page on to everybody
        m = _PERSON.search(c.body)
        return _v("likely", "may_be_kept", around(c.body, m[0])) if m and _LOGGED.search(c.body) else _v("notice", "just_a_remark", c.evidence)
    if c.plugin == "10097":
        near = around(c.body, c.evidence, 60)
        return _v("likely", "password_hash", near) if re.match(r"\$(?:2[aby]|argon2\w*|[156]|y)\$", c.evidence) or re.search(r"(?i)pass|pwd|\bpin|code_?hash|パスワード", near) else _v("notice", "just_a_remark", near)
    if c.plugin == "10044":
        m = _PERSON.search(c.body)
        return _v("sure", "people_in_redirect", around(c.body, m[0])) if m else _v("false", "says_nothing", c.body[:120])
    digits = re.sub(r"\D", "", c.evidence)
    near = around(c.body, c.evidence, 80)
    if not 13 <= len(digits) <= 16 or not _luhn(digits):
        return _v("false", "other_number", near)
    if re.search(r"(?i)placeholder|\be\.?g\b|example|sample|test|barcode|\bean\b|gtin|\bupc\b|\breference\b|(?:part|item|stock|serial|order|invoice|asset|meter|batch|parcel|tracking|consignment|membership|reference|ref|catalogue|model|policy|ticket)\s*(?:no\b|number|code|ref|id\b|[:#])|tracking|consignment|例[:：）)]|テスト|サンプル|見本|JAN|商品(?:コード|番号)|品番|型番|注文番号|伝票|追跡|sku|isbn|product|order[_-]?(?:id|no)|\bid\b|src=|href=|data-", near):
        return _v("false", "other_number", near)
    return _v("likely", "card_number", near)


_STATIC = re.compile(r"(?i)^(?:image/|font/|text/css|audio/|video/|application/(?:font|x-font|vnd\.ms-fontobject))")
_LOGGED = re.compile(r"(?i)(?:^|\n)cookie:[^\r\n]*(?:sess|sid|auth|token)|\b(?:log|sign)(?:ged|ed)?[ _-]?(?:out|in as)\b|welcome back|\bmy ?page\b|\byour (?:balance|payslips?|statements?|appointments?|bookings?|orders|invoices?|tenancy|results)\b|(?:order|booking|payment) history|<h1[^>]*>\s*(?:(?:your|my)\b|[^<]*\b(?:statement|payslip|balance|invoice)\b)|ログアウト|マイページ|様(?:の|、|\s|<)|口座|予約履歴|注文履歴|請求|給与|明細")


_OWN_PATH = re.compile(r"(?i)/(?:my|account|accounts|member|members|portal|profile|orders?|bookings?|patients?|staff|admin|mypage)(?:/|\b)")


def _headers(c: Case) -> Verdict:
    p, ref = c.plugin, c.ref
    redirect, failed = 300 <= c.status < 400, c.status >= 400
    policy = c.head("content-security-policy")
    in_page = re.search(r"(?i)<meta[^>]+http-equiv=['\"]?content-security-policy['\"]?[^>]*>", c.body)
    if p == "10038":
        if policy or in_page:
            return _v("false", "is_there", f"Content-Security-Policy: {policy}" if policy else in_page[0]) if not ref.endswith("-3") else _v("likely", "only_reported", policy or in_page[0])
        if c.head("content-security-policy-report-only") and ref.endswith("-1"):
            return _v("likely", "only_reported", "Content-Security-Policy-Report-Only")
    elif p == "10020":
        if re.fullmatch(r"(?i)\s*(?:deny|sameorigin)\s*", c.head("x-frame-options") or "") or "frame-ancestors" in policy:
            return _v("false", "is_there", f"X-Frame-Options: {c.head('x-frame-options')}" if c.head("x-frame-options") else around(policy, "frame-ancestors", 60))
    elif p == "10021":
        if c.head("x-content-type-options").strip().lower() == "nosniff":
            return _v("false", "is_there", "X-Content-Type-Options: nosniff")
        if redirect or not c.body and c.head("content-length") in ("", "0"):
            return _v("false", "does_not_matter", str(c.status), status=c.status)
        if _STATIC.match(c.type) or c.type == "text/plain":          # a fixed file of the site cannot be taken for something else. What visitors uploaded can, and so can a text that a program puts together
            sent = re.search(r"(?i)(?:^|[/_\"=-])(?:upload\w*|avatars?|attachments?|user[-_]?(?:files|content|images))(?![a-z])", c.path + " " + c.head("content-disposition"))
            return _v("likely", "is_missing", "X-Content-Type-Options") if sent or c.type == "text/plain" and urlsplit(c.uri).query else _v("false", "does_not_matter", c.type, status=c.status)
        return _v("false", "does_not_matter", str(c.status), status=c.status) if failed else _v("likely", "is_missing", "X-Content-Type-Options")
    elif p == "10019":
        return _v("false", "is_there", c.head("content-type")) if c.type else _v("false", "does_not_matter", str(c.status), status=c.status) if not c.body else _v("likely", "is_missing", "Content-Type")
    elif p == "10055" and "style-src" in c.name and ("unsafe-inline" not in (program := (re.search(r"script-src[^;]*", policy) or re.search(r"default-src[^;]*", policy) or [""])[0]) or re.search(r"'(?:nonce-|sha\d+-|strict-dynamic)", program)):
        return _v("notice", "just_a_remark", c.evidence or policy)          # only looks can be put in, no program
    elif p == "10055":
        if "unsafe-inline" in c.name + c.evidence and re.search(r"script-src[^;]*'(?:nonce-|sha\d+-|strict-dynamic)", policy) and "style-src" not in c.name:
            return _v("false", "nonce_wins", policy)
        return _v("likely", "weak_policy", c.evidence or policy) if (policy or in_page) and c.risk >= 1 else _v("notice", "just_a_remark", c.evidence or policy)
    elif p == "10015":
        own = c.page and (_LOGGED.search(c.body) or _LOGGED.search(c.request) and _OWN_PATH.search(c.path))          # ZAP sends the cookie of a login with every request, also to pages for everybody
        if re.search(r"(?i)no-store|private", c.head("cache-control")) or c.risk == 0 and not own:
            return _v("notice", "just_a_remark", c.head("cache-control"))
        return _v("likely", "may_be_kept", f"Cache-Control: {c.head('cache-control') or '–'}") if own else _v("false", "does_not_matter", str(c.status), status=c.status)
    elif p == "90003":
        src = (re.search(r"(?i)(?:src|href)=['\"]?([^'\"\s>]+)", c.evidence) or ["", ""])[1]
        there, home = urlsplit(urljoin(c.uri, src)).hostname or "", urlsplit(c.uri).hostname or ""
        if "integrity=" in c.evidence:
            return _v("false", "is_there", c.evidence)
        if _site(there) == _site(home):
            return _v("false", "own_file", c.evidence)
        if re.search(r"(?i)//fonts\.|/css2?\?family=|googletagmanager|google-analytics|recaptcha|maps\.googleapis|js\.stripe|connect\.facebook|platform\.twitter|rel=['\"]?(?:canonical|icon|preconnect|dns-prefetch|alternate)", c.evidence):
            return _v("false", "changes_by_design", c.evidence)
        return _v("likely", "no_seal", c.evidence)
    else:
        return _v("notice", "just_a_remark", c.evidence)
    if p == "10020" and c.page and re.search(r"(?i)/(?:embed|embedded|widgets?|iframe)(?:/|\b)", c.path) and not re.search(r"(?i)<form\b[^>]*method=['\"]?post|type=['\"]?password", c.body):
        return _v("false", "meant_for_frames", c.path)
    # a page policy protects pages
    if redirect or failed or not c.page or c.body and "<" not in c.body:
        return _v("false", "does_not_matter", c.type if not (redirect or failed) else str(c.status), status=c.status)
    return _v("likely", "is_missing", {"10038": "Content-Security-Policy", "10020": "X-Frame-Options"}.get(p, c.param))


_SESSION = re.compile(r"(?i)sess|(?:^|[._-])sid$|^sid|auth|(?<!csrf)(?<!xsrf)[-_]?token|jwt|login|remember|ticket|connect\.sid|^\.?aspx|identity|member|user_?id|account")
_PLAIN = re.compile(r"(?i)^(?:lang(?:uage)?|locale|theme|font|fontsize|color|_ga\w*|_gid|_gat\w*|_fbp|_gcl\w*|__utm\w*|consent|cookie_?(?:ok|consent|banner|notice)|banner|notice|popup|tz|timezone|viewed|view_?mode|display|layout|sort|currency|region|area|store|shop|country|ab_?test|awsalb\w*|cf_\w+|__cf\w*|incap\w*|bigip\w*|device|pref\w*|tutorial|first_?visit|ref(?:errer)?|recent\w*|history|calendar\w*|tab|wordpress_test_cookie|\w*(?:count|sort|_?order_?by|per_?page))$")


def _cookie(c: Case) -> Verdict:
    if c.plugin == "10029":
        return _v("notice", "just_a_remark", c.evidence)
    name = c.param or re.sub(r"(?i)^set-cookie:\s*", "", c.evidence).split("=")[0].strip()
    line = next((v for k, v in c.headers if k == "set-cookie" and v.split("=")[0].strip() == name), "")
    if not line:
        return _v("unsure", "no_proof", c.evidence)
    low = line.lower()
    value = line.partition("=")[2].partition(";")[0]
    want = {"10010": "httponly", "10011": "secure", "10054": "samesite", "90033": ""}.get(c.plugin, "")
    if want and re.search(rf";\s*{want}\b(?!=none)", low) and not (want == "samesite" and "samesite=none" in low):
        return _v("false", "is_there", line)
    if value in ("", "deleted", '""') or re.search(r"max-age=0\b|expires=thu, 01[- ]jan[- ]1970", low):
        return _v("false", "cookie_ends", line)
    if want == "httponly" and re.search(r"(?i)csrf|xsrf", name):
        return _v("false", "meant_to_be_read", line)
    if _PLAIN.match(name):
        return _v("false", "only_taste", line, name=name)
    if want == "":
        return _v("notice", "just_a_remark", line)
    if not _SESSION.search(name) and not re.search(r"(?i)role|admin|priv|key|code|user", name) and re.fullmatch(r"[a-z.,_|-]{1,40}|\W?[a-z]+\d{1,3}|\d{1,4}|[a-z]{2}-[A-Z]{2}", value):          # words and small numbers prove nobody's identity
        return _v("false", "only_taste", line, name=name)
    if _SESSION.search(name) or len(value) >= 24 and re.search(r"\d", value) and re.search(r"[A-Za-z]", value):
        return _v("likely", "cookie_open", line, name=name, flag={"httponly": "HttpOnly", "secure": "Secure", "samesite": "SameSite"}[want])
    return _v("unsure", "which_cookie", line, name=name)


def _csrf(c: Case) -> Verdict:
    start = c.body.find(c.evidence) if c.evidence else -1
    if start < 0:
        m = re.search(r"(?i)<form\b[^>]*>", c.evidence or c.body)
        start = c.body.find(m[0]) if m else -1
    if start < 0:
        return _v("unsure", "no_proof", c.evidence)
    form = c.body[start:(c.body.lower().find("</form", start) + 1 or start + 4000)]
    tag = re.match(r"<form\b[^>]*>", form, re.I)
    if not tag or not re.search(r"(?i)method\s*=\s*['\"]?post", tag[0]):
        return _v("false", "only_asks", tag[0] if tag else c.evidence)
    for field_ in re.findall(r"(?i)<input\b[^>]*>", form) + re.findall(r"(?i)<meta\b[^>]*(?:csrf|xsrf)[^>]*>", c.body):
        value = re.search(r"(?i)(?:value|content)\s*=\s*['\"]([^'\"]*)", field_)
        name = re.search(r"(?i)name\s*=\s*['\"]?([\w.\[\]-]+)", field_)
        if value and re.search(r"(?i)hidden|<meta", field_) and (len(value[1]) >= 16 and re.search(r"\d", value[1]) and re.search(r"[A-Za-z]", value[1]) or name and re.search(r"(?i)csrf|xsrf|nonce|token|authenticity", name[1]) and len(value[1]) >= 8):
            return _v("false", "has_token", field_)
    outside = re.search(r"(?i)<input\b[^>]*name=['\"]?[\w-]*(?:csrf|xsrf|verificationtoken|antiforgery|authenticity)[^>]*value=['\"][^'\"]{16,}['\"][^>]*>", c.body)
    if outside and re.search(r"(?is)(?:setRequestHeader|headers?\b).{0,80}(?:csrf|xsrf|verificationtoken|antiforgery|authenticity)", c.body):          # a script of the page sends it
        return _v("false", "has_token", outside[0])
    to, home = urlsplit((re.search(r"(?i)\baction\s*=\s*['\"]?([^'\"\s>]+)", tag[0]) or ["", ""])[1]).hostname, urlsplit(c.uri).hostname or ""
    if to and _site(to) != _site(home):
        return _v("false", "goes_elsewhere", tag[0])
    shown = re.sub(r"(?i)\btype\s*=\s*['\"]?submit['\"]?", "", form)          # every button says so
    changes = re.search(r"(?i)\b(?:change|delete|remove|save|send|submit|register|sign up|apply|join|order now|place (?:an? |your )?order|buy|pay|donate|book (?:now|a|an|this|your)|update|subscribe|cancel|confirm|upload|comment|reply|enrol|request a)\b|変更|削除|登録|送信|申込|注文|購入", shown)
    if re.search(r"(?i)\b(?:search|find|filter|look ?up|sort by)\b|検索|さがす|探す|絞り込|name=['\"]?(?:q|query|keywords?|kw|word)\b", shown) and not changes and not re.search(r"(?i)type=['\"]?password", form):
        return _v("false", "only_asks", tag[0])
    if re.search(r"(?i)type=['\"]?password", form) and re.search(r"(?i)log ?in|sign[ _]?in|log ?on|session|auth|ログイン", shown) and not re.search(r"(?i)(?:change|new|confirm|repeat)[ _-]?(?:your )?pass|register|sign up|create (?:an |your )?account|変更|新しいパスワード|登録", shown):
        return _v("unsure", "login_form", tag[0])
    return _v("likely", "no_token", tag[0])


def _cors(c: Case) -> Verdict:
    allow, creds = c.head("access-control-allow-origin"), c.head("access-control-allow-credentials").strip().lower() == "true"
    if not allow:
        return _v("unsure", "no_proof", c.evidence)
    asked = (re.search(r"(?im)^origin:\s*(\S+)", c.request) or ["", ""])[1]
    if creds and allow != "*" and (allow == "null" or allow == asked and urlsplit(asked).hostname != urlsplit(c.uri).hostname):
        return _v("sure", "anyone_with_cookie", f"Access-Control-Allow-Origin: {allow} / Allow-Credentials: true")
    if _STATIC.match(c.type) or c.type in ("application/javascript", "text/javascript"):
        return _v("false", "public_anyway", f"{c.type}  Access-Control-Allow-Origin: {allow}")
    m = _PERSON.search(c.body) if re.search(r"(?i)\"\w*(?:name|kana|氏名|person|contact)\w*\"\s*:", c.body) else re.search(r"(?<!\d)(?:\+44 ?|0)7\d{3}[ -]?\d{3}[ -]?\d{3}(?!\d)", c.body)          # an office has a telephone, too, but no mobile
    m = m or re.search(r"(?i)\"(?:dept|department|employees?|staff\w*|extension|bank\w*|sort_?code|salary|kana|社員\w*|内線|部署)\"\s*:", c.body)
    if m and c.type == "application/json":
        return _v("likely", "people_for_anyone", around(c.body, m[0]))
    return _v("false", "public_anyway", f"Access-Control-Allow-Origin: {allow}")


def _library(c: Case) -> Verdict:
    named = re.search(r"\d+\.\d+(?:\.\d+)?", c.evidence)
    real = re.search(r"(?:jQuery(?: JavaScript Library)?|Bootstrap|AngularJS|Vue\.js|Lodash|Moment\.js|Handlebars|DOMPurify)\s+v?(\d+\.\d+(?:\.\d+)?)", c.body[:3000]) if c.type in ("application/javascript", "text/javascript") else None
    if named and real and real[1] != named[0]:
        return _v("false", "newer_inside", real[0], named=named[0], real=real[1])
    if c.page and c.evidence and c.evidence in c.body and not re.search(r"(?is)<script\b(?:(?!</script).)*" + re.escape(c.evidence), c.body):
        return _v("false", "article", _shown(c, c.evidence))
    if not c.page and not real and c.head("content-length") == str(len(c.body.encode())) and len(c.body) < 1000:
        return _v("false", "only_the_name", c.body[:200])
    if c.page and re.search(r"<!--(?:(?!-->).)*" + re.escape(c.evidence), c.body, re.S) and c.evidence not in re.sub(r"<!--.*?-->", "", c.body, flags=re.S):
        return _v("false", "switched_off", _shown(c, c.evidence))
    return _v("likely", "old_library", (c.evidence + "  " + " ".join(re.findall(r"CVE-\d{4}-\d+", c.other)[:4])).strip())


def _crlf(c: Case) -> Verdict:
    m = re.search(r"(?:%0d%0a|%0a|\r\n|\n)\s*([\w-]+)\s*:\s*([^\r\n%;]+)", c.attack, re.I)
    if m:
        got = next((f"{k}: {v}" for k, v in c.headers if k == m[1].lower() and unquote_plus(m[2]).strip() in v), "")
        if got:
            return _v("sure", "header_added", got)
    return _v("false", "stays_one_line", next((f"{k}: {v}" for k, v in c.headers if "%0" in v.lower()), str(c.status)))


_SAFE_TECH = re.compile(r"(?i)php|java|tomcat|jsession|asp\.net|iis|express|node|python|gunicorn|werkzeug|uvicorn|puma|rails|passenger|ruby|wordpress|laravel|django|next\.js|golang|kestrel|jetty|spring")


def _crash(c: Case) -> Verdict:
    m = re.search(r"(?i)stack smashing|segmentation fault|core dumped|buffer overflow detected|access violation|AddressSanitizer", c.body)
    if m:
        return _v("sure", "memory_broken", _shown(c, m[0]))
    if (m := re.search(r"URIError|URI malformed|Malformed URI|invalid %-?encoding|Invalid query parameters", c.body)):
        return _v("false", "refused", _shown(c, m[0]), status=c.status)
    if 300 <= c.status < 500:
        return _v("false", "refused", str(c.status), status=c.status)
    if c.status == 200:
        return _v("false", "usual_page", "200")
    tech = _SAFE_TECH.search(" ".join(f"{k} {v}" for k, v in c.headers) + " " + c.path)
    if tech and c.plugin == "30001" or tech and c.plugin == "30002":
        return _v("false", "safe_language", tech[0], name=tech[0])
    return _v("unsure", "fell_over", str(c.status), status=c.status)


def _version(c: Case) -> Verdict:
    value = c.evidence or next((v for k, v in c.headers if k in ("server", "x-powered-by", "x-aspnet-version")), "")
    if c.plugin == "10061":
        return _v("likely", "tells_version", value)
    return _v("likely", "tells_version", value) if re.search(r"\d+\.\d+|/\d", value) else _v("false", "no_version", value)


def _transport(c: Case) -> Verdict:
    https = c.uri.lower().startswith("https:")
    if c.plugin == "10035":
        if not https:
            return _v("false", "only_https", c.uri[:120])
        value = c.head("strict-transport-security")
        age = re.search(r"(?i)max-age\s*=\s*\"?(\d+)", value)
        if value and age and int(age[1]) >= 86400:
            return _v("false", "is_there", f"Strict-Transport-Security: {value}")
        return _v("likely", "weak_hsts" if value else "is_missing", f"Strict-Transport-Security: {value}" if value else "Strict-Transport-Security")
    if c.plugin == "10040":
        page = re.sub(r"<!--.*?-->", "", c.body, flags=re.S)
        m = re.search(r"(?i)<(?:script|iframe|img|link|audio|video|source|object|embed|form)\b[^>]*(?:src|href|data|action)\s*=\s*['\"]?http://[^>]*>", page)
        return _v("likely", "loads_unprotected", m[0]) if m else _v("false", "only_a_link", _shown(c, "http://"))
    if c.plugin in ("10041", "10042"):
        m = re.search(r"(?i)<form\b[^>]*action\s*=\s*['\"]?http://[^>]*>", c.body)
        return _v("likely", "loads_unprotected", m[0]) if m or not https else _v("false", "only_a_link", c.evidence)
    if c.plugin == "10047":
        return _v("false", "sent_on_to_https", f"Location: {c.head('location')}") if 300 <= c.status < 400 and c.head("location").startswith("https:") else _v("likely", "also_unprotected", c.uri[:120])
    if c.plugin == "10105":
        return _v("likely", "password_unprotected", c.evidence) if not https else _v("notice", "just_a_remark", c.evidence)
    return _v("likely", "also_unprotected", c.uri[:120])


def _url_secret(c: Case) -> Verdict:
    q = dict(parse_qsl(urlsplit(c.uri).query, keep_blank_values=True))
    names = [k for k in q if re.search(r"(?i)pass|pwd|token|session|sid|jwt|secret|api_?key|auth", k)]
    if re.search(r"(?i);jsessionid=\w{8,}", c.uri):
        return _v("likely", "secret_in_address", re.search(r"(?i);jsessionid=\w{8,}", c.uri)[0])
    good = [k for k in names if len(q[k]) >= 6 and not re.search(r"(?i)csrf|xsrf", k) and not re.fullmatch(r"(?i)(?:page|next|prev|offset|cursor|start)[-_]?\d{0,5}", q[k])]
    if good:
        return _v("likely", "secret_in_address", f"{good[0]}={q[good[0]][:4]}…", name=good[0])
    if names or not q:
        return _v("false", "nothing_secret", urlsplit(c.uri).query[:120])
    m = next((k for k, v in q.items() if _PERSON.fullmatch(v)), "")
    return _v("likely", "secret_in_address", f"{m}={q[m][:3]}…", name=m) if m else _v("false", "nothing_secret", urlsplit(c.uri).query[:120])


_BY_KIND = {"sqli": _sqli, "command": _file, "traversal": _file, "xss": _xss, "redirect": _redirect, "leftover": _leftover, "listing": _listing, "error": _error, "inside": _inside, "personal": _personal, "headers": _headers, "cookie": _cookie, "csrf": _csrf, "cors": _cors, "library": _library, "crlf": _crlf, "crash": _crash, "version": _version, "transport": _transport, "url_secret": _url_secret}


def judge(c: Case) -> Verdict:
    if c.plugin in NOTICES:
        return _v("notice", "just_a_remark", c.evidence or c.attack)
    rule = _BY_KIND.get(kind_of(c.plugin, c.cwe))
    if rule is None:
        return _v("notice", "just_a_remark", c.evidence) if c.risk == 0 else _v("unsure", "unknown_rule", c.evidence)
    if not c.status and not c.body:          # a report without the answers of the server
        return _v("notice", "just_a_remark", c.evidence) if c.risk == 0 else _v("unsure", "no_answer", c.evidence)
    return rule(c)
