"""Takes the papers of a company apart: clauses, tables, mails, chats, and what kind of sentence each one is.

The scheme asks for different things. A process needs a rule. "Within 14 days" needs a record with dates. "All devices" needs a
list that is really filled in. So every sentence and every table gets a kind here, before anything is judged:

rule   an obligation:            "must be approved", "Do not share it", "may only be used", "Ask Liam first"
ask    a question:               "Has everyone got it?", "The form asks if we ..."; never evidence
done   something that happened:  "Two accounts were disabled", a row with a date in a record, a mail that was sent
weak   not a rule yet:           "should", "we aim to", "to be agreed", "next year"
is     a description:            "Windows Firewall is on"
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

from ai_core import dates, regulation
from ai_core.words_en import MONTH

RULE, DONE, WEAK, IS, ASK = "rule", "done", "weak", "is", "ask"

# "has everyone got the two step thing?" - somebody wants to know, so nothing is shown by it. In a chat the question mark is often missing.
_ASKS = re.compile(r"\?(?:[\s\"')\]]|$)|^(?:(?:hi|hey|hello|morning|and|so|also|but|ok|btw|sorry)\b[ ,]*)*(?:has|have|is|are|do|does|did|can|could|shall|was|were|would|who|what|when|where|why|how|which)(?:n't)? (?:everyone|everybody|anyone|anybody|somebody|someone|you|we|they|there|the|it|that|this|I|he|she|our|your|any|all|much|many|often|long)\b"
                   r"|\b(?:asks?|asked|asking|wants? to know|wonder(?:s|ed|ing)?|not sure|no idea|don't know|to find out) (?:us |me |them |him |her )?(?:if|whether|who|what|how|when)\b", re.I)

_WEAK = re.compile(r"\b(?:should(?:n't)?(?! (?:you|anyone|somebody|there|a |an |any )\b)|ought to|aims? to|(?:try|tries|trying|strive|hopes?|hoping|intends?|planning|plans?|planned|wants?|would like|(?:am|is|are|'re) going) to|endeavours?|wherever practical|recommend(?:s|ed)?|advis(?:es?|able)|ideally|"
                   r"to be (?:agreed|decided|confirmed|written|done|set up|arranged|discussed|completed)|TBC|TBD|to ?do\b|not (?:yet )?(?:finished|final|approved|decided)|still (?:to|need|have) (?:to )?|need to (?:ask|check|find|look|sort|get|decide|think|write|set)|"
                   r"(?:look|looking) (?:at|into)|consider(?:s|ing)?|think(?:ing)? (?:about|of)|(?:is|are) (?:being )?(?:planned|scheduled|proposed)|(?:planned|scheduled|pencilled in|due) (?:for|in)|in progress|under way|next (?:year|quarter|month|spring|summer|autumn)|in the new year|one day|some ?time|when (?:we|I) (?:have|get) (?:time|round)|"
                   r"will (?:be )?(?:look|consider|introduc|roll|review|decid|discuss|start|replac|write|written|sort|switch|turn)\w*|(?:decision|quote|approval) (?:in|is due|pending|expected|awaited)|find out whether|suggest(?:s|ed|ion)?|please (?:replace|consider|think)|(?:it )?would be (?:good|better|nice)|could (?:we|you|somebody))\b", re.I)
_RULE = re.compile(r"\b(?:must|shall|may (?:only|not)|can only|(?:is|are) (?:not )?(?:required|obliged|expected|permitted|allowed|forbidden|prohibited|banned)|(?:has|have|needs?) to|not (?:permitted|allowed|acceptable)|no[- ]one (?:may|is to)|nobody (?:may|is to|plugs)|"
                   r"only (?:\w+ ){1,4}may|(?:is|are) to be|forbidden|prohibited|mandatory|compulsory)\b", re.I)
_SOFT = re.compile(r"\b(?:will|cannot|can't|never|always|at (?:the )?(?:least|latest)|no more than|within \w+ (?:working )?(?:hours?|days?)|minimum|nobody else|no[- ]one else)\b", re.I)          # a rule in a policy, a plain fact in a report
_ORDER = re.compile(r"^(?:(?:please|then|also|always|and|so|if [^,]{3,80},|when [^,]{3,80},|before [^,]{3,80},|after [^,]{3,80},)\s+)*(?:please\s+)?(?:do(?:n't| not)|never|ask|use|keep|tell|change|report|ring|call|phone|lock|switch|turn|set|install|remove|delete|disable|enable|check|make sure|ensure|choose|pick|log|sign|send|contact|"
                    r"store|save|write|let|give|get|take|put|update|connect|unplug|disconnect|stop|open|close|speak|email|raise|fill|add|avoid|think|leave|bring|hand|return|only (?:use|install|connect|open)|no\b)\b", re.I)
_PAST = (r"went|took|gave|made|did|got|found|ran|sent|told|said|met|left|came|put|set up|held|kept|wrote|saw|began|let|bought|paid|spoke|rang|swept|cut|shut|reset|rebuilt|withdrew|lost")
_DONE = re.compile(rf"\b(?:was|were|has been|have been|had been|(?:has|have|had|'ve|'s) (?:now |all |since |just |already |also )?(?:\w+ed|{_PAST}|done|gone|taken|given|written|run|put|set|cut|shut|reset|been))\b|(?<!is )(?<!are )(?<!be )(?<!being )(?<!not )(?<!get )(?<!gets )\b(?:{_PAST})\b"
                   r"|\b(?:I|we|he|she|they|it|IT|[A-Z][a-z]+)(?: and (?:I|[A-Z][a-z]+))? (?:\w+ly |also |then |now )?[a-z]+ed\b|^(?:(?!(?:is|are|be|being|not|must|gets?)\b)[\w-]+ ){0,5}(?:changed|removed|disabled|deleted|installed|checked|completed|reviewed|updated|replaced|enabled|approved|closed|done|patched|applied|tested|blocked|revoked|wiped)\b", re.S)
_NOT = re.compile(r"\b(?:is|are|was|were|has|have|had|do|does|did|can|could|will|would)(?: not|n't)\b|\bcannot\b|\bnot (?:yet|on|enabled|installed|set|active|available|switched|turned|in place|configured|possible|known|sure|all|every|every(?:one|body)|recorded|written|done|used|tested)\b|\b(?:nobody|no[- ]one|none|nothing|neither|never)\b"
                  r"|\b(?:there (?:is|are|was|were) no|(?:we|I) have no|has no|no [\w -]{2,40} (?:yet|so far|at (?:the|this) moment|in place|recorded|available))\b|\bwithout (?:a |any )|\b(?:holds?|have|has|had|got|keeps?|uses?|gets?|with|say|says) (?:no|nothing|none)\b", re.I)
_MAIL = re.compile(r"(?m)^\s*(?:>\s*)?[*_]*(?:Subject|Re|To|From|Cc|Bcc|Sent|Date|Received|Reply-To)[*_]*\s*:", re.I)
_NOTICE = re.compile(r"\b(?:e-?mails?|memo|notice|newsletter|announcement|message|chat|slack|teams|whatsapp|noticeboard|intranet post|all[- ]staff|letter)\b", re.I)
_RECORD = re.compile(r"\b(?:minutes|meetings?|reviews?|logs?|reports?|records?|audits?|checks?|history|results?|tickets?|stand-?up|catch-?up|diary|journal|visits?|stocktake|completed|leavers|starters|joiners)\b", re.I)
_CONTRACT = re.compile(r"\b(?:contract|agreement|terms|statement of work|SoW|SLA|service (?:schedule|description|level)|schedule \d|quotation|proposal|order form)\b", re.I)
_LEDGER = re.compile(r"\b(?:list|register|inventory|assets?|kit|directory|contacts|overview|schedule|devices|hardware|services|logins|subscriptions|accounts)\b", re.I)
_SETTING = re.compile(r"\b(?:settings?|config(?:uration)?|set-?up|baseline|build|export|group policy|GPO|policy (?:values|export)|parameters?|firewall rules?|Intune|MDM|console|dashboard|status)\b", re.I)
_REGULATION = re.compile(r"\b(?:polic(?:y|ies)|procedures?|handbook|rules|guid(?:e|elines|ance)|standards?|manual|code of|how to|how we|instructions?|process|checklist|do'?s and don'?ts)\b", re.I)
_DRAFT = re.compile(r"[(\[]\s*(?:draft|old|superseded|withdrawn|not (?:yet )?approved|for discussion|proposal)\b[^)\]]*[)\]]|(?:^|[_\s-])(?:draft|superseded|obsolete|withdrawn)(?:$|[_\s.\d-])", re.I)
_DRAFT_LINE = re.compile(r"^\W*(?:status|version)?\W*(?:\w+ )?(?:draft\b|not (?:yet )?(?:approved|in force)|(?:this is )?(?:only |just |still )?an? (?:first )?draft)", re.I)
_PLANS = re.compile(r"\b(?:to[- ]?do|next steps?|actions?|suggestions?|recommendations?|plans?|open points|wish ?list|ideas|still open|outstanding|coming up)\b(?! taken)", re.I)
_DATE = re.compile(dates.ANY, re.I)
_SHORT = re.compile(rf"(?<![\d/.-])\d{{1,2}}[/.-]\d{{1,2}}[/.-]\d{{2}}(?![\d/-])|(?<!\d)\d{{1,2}}(?:st|nd|rd|th)?[ -]{MONTH}[ -]['’]?\d{{2}}(?!\d)", re.I)
_MONTH_YEAR = re.compile(rf"\b{MONTH},?\s+20\d\d\b|(?<!\d)20\d\d-(?:0[1-9]|1[0-2])(?![-\d])|(?<![\d/])(?:0[1-9]|1[0-2])/20\d\d(?!\d)", re.I)
_DAY_MONTH = re.compile(rf"(?<!\d)\d{{1,2}}(?:st|nd|rd|th)?(?: of)?[ -]{MONTH}\b(?!,?[ -]\d)|\b{MONTH} \d{{1,2}}(?:st|nd|rd|th)?\b(?!,? \d{{4}})", re.I)
_SENTENCE = re.compile(r"(?<=[.!?])[\"')\]]?\s+(?=[\"'(\[]?[A-Z0-9£])")
_ABBREVIATED = re.compile(r"\b(?:e\.g|i\.e|etc|approx|no|nos|vs|Mr|Mrs|Ms|Dr|St|ext|incl|excl|max|min|v|a\.m|p\.m|[A-Z])\.$", re.I)
BLANK = {"", "-", "--", "/", "?", "??", "n/k", "unknown", "tbc", "tbd", "to be confirmed", "to do", "todo", "not known", "not recorded", "blank", "none", "nan", "n/a", "na", "pending", "...", "x?", "not checked", "to check"}


def norm(text: str) -> str:
    return unicodedata.normalize("NFKC", str(text)).translate({0x2018: "'", 0x2019: "'", 0x201C: '"', 0x201D: '"', 0x2010: "-", 0x2011: "-", 0x2013: "-", 0x2014: "-", 0x2212: "-"})


def days(text: str, year: int | None = None) -> list[date]:
    """Every date in a text, British order. "June 2026" counts as its first day: the last thing that is certain. ``year`` is for "13 Nov"."""
    text, out = norm(text), []
    for pattern in (_DATE, _SHORT, _MONTH_YEAR, _DAY_MONTH):
        if pattern is _DAY_MONTH and not year:
            continue
        for m in pattern.finditer(text):
            said = re.sub(r"^(\d\d)/(\d{4})$", r"\2-\1", m.group())
            if d := dates.day(said, year if pattern is _DAY_MONTH else None):
                out.append(date.fromisoformat(d))
        text = pattern.sub(lambda m: " " * len(m.group()), text)
    return out


def kind_of(sentence: str, where: str = "") -> str:
    """rule / done / weak / is. ``where``: in a policy or a mail "always" and "within 14 days" are a rule, in a report or a list of settings they are a fact."""
    s = re.sub(r"^\s*(?:[-*•]|\(?\w{1,3}[.)])\s+", "", norm(sentence).strip())
    if _ASKS.search(re.sub(r"^(?:\[[^\]]*\]\s*)?(?:[A-Z][\w.'-]*(?: [A-Z][\w.'-]*){0,2}|[A-Z]{2,3}): ", "", s)) and " / " not in s:          # the name of the speaker is no part of it
        return ASK
    if _WEAK.search(s) and not re.search(r"\b(?:must|shall|is required|are required|may not|not allowed|not permitted)\b", s, re.I):
        return WEAK
    if _RULE.search(s) or where not in ("setting", "record", "ledger") and _ORDER.match(s):
        return RULE
    if _DONE.search(s):
        return DONE
    return RULE if where in ("rule", "notice", "contract") and _SOFT.search(s) else IS


def negated(sentence: str) -> bool:
    """"MFA is not switched on", "there is no list": the words are there, and it says the opposite. An order ("Do not share it") is no denial."""
    s = norm(sentence).strip()
    return bool(_NOT.search(s)) and kind_of(s) != RULE


@dataclass
class Unit:
    """One clause, one mail, one message or one table: the smallest thing that is quoted."""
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
    year: int | None = None         # for "13 Nov" without a year

    def about(self) -> str:
        return f"{self.head} {self.context}\n{self.text}"


@dataclass
class Paper:
    id: str
    name: str
    title: str
    version: str
    effective: str
    units: list[Unit]
    people: str = ""                # the clause that says whom and what the paper covers
    draft: bool = False
    source: str = ""
    level: str = "internal"
    text: str = ""

    def cite(self) -> str:
        """Password Policy (version 3)"""
        return self.title + (f" (version {self.version})" if self.version else "")


def _split(line: str) -> list[str]:
    out: list[str] = []
    for part in _SENTENCE.split(line):
        if out and _ABBREVIATED.search(out[-1]):
            out[-1] += " " + part
        elif part.strip():
            out.append(part.strip())
    return out


def _sentences(text: str, where: str = "", plans: bool = False) -> list[tuple[str, str]]:
    """(sentence, kind). An item of a list inherits the kind of the line that leads to it: "You must:", "To do", "Removed today:"."""
    out, lead = [], ""
    for line in text.split("\n"):
        line = line.strip()
        if not line or line.startswith(("|", "#")) or _MAIL.match(line) and not re.match(r"[*_>\s]*Subject", line, re.I):
            continue
        item = re.match(r"^\s*(?:[-*•▪◦–]|\[[ xX]?\]|\(?(?:\d{1,2}|[a-z]|[ivx]{1,4})[.)])\s+", line)
        for s in _split(line):
            if len(s) < 2:
                continue
            k = kind_of(s, where)
            if item and lead and k == IS:
                k = lead
            if plans and (item or k != DONE):          # below "To do" or "Next steps" nothing has happened yet
                k = WEAK
            out.append((s, k))
        if not item:
            lead = out[-1][1] if out and line.endswith(":") else ""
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
            notes = [r for r in body if width >= 4 and sum(bool(c) for c in r) == 1 and max(map(len, r)) > 24]          # a remark below the list is not a line of the list
            rest.extend(" ".join(c for c in r if c) for r in notes)
            body = [r for r in body if r not in notes]
            for above, r in zip(body, body[1:]):          # ditto marks
                r[:] = [a if re.fullmatch(r"(?:\"|''|〃|ditto|do\.|as above|same)", c, re.I) else c for a, c in zip(above, r)]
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
    head = " | ".join(norm(c) for c in columns)
    if re.search(r"\b(?:setting|current value|configured|value)\b", head, re.I) and len(columns) <= 6:
        return "setting"
    if re.search(r"(?:^|\| )(?:date|when|day|month|week|period)\b|\b(?:date|day|reviewed|checked|installed|completed|released|leaving|left|attended|closed|disabled) (?:on|date|by|at)\b|\blast (?:working )?day\b|\b(?:installed|applied|completed|done)(?: on| by)?(?:$| \|)", head, re.I) and not re.search(r"\b(?:bought|purchased?|warranty)\b", head, re.I):
        return "record"
    if _SETTING.search(name) and not _LEDGER.search(name) or re.search(r"\b(?:action|port|status|state|enabled|on/off)\b", head, re.I):
        return "setting"
    if _RECORD.search(name) and not _LEDGER.search(name):
        return "record"
    return "ledger"


_STAMP = rf"(?:\d{{4}}-\d{{2}}-\d{{2}}|\d{{1,2}}/\d{{1,2}}/\d{{2,4}}|\d{{1,2}}(?:st|nd|rd|th)? {MONTH}(?:,? \d{{2,4}})?|{MONTH} \d{{1,2}}(?:st|nd|rd|th)?,? \d{{4}})"
_CLOCK = r"\d{1,2}[:.]\d{2}(?::\d{2})?(?: ?[ap]m)?"
_POST = re.compile(rf"^\s*[*_]*\[?\s*(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? )?(?P<day>{_STAMP})[,\sT]+(?:at )?(?P<clock>{_CLOCK})\s*\]?\s*(?:[-–|]\s*)?[*_]*(?P<who>[^:|\n]{{0,40}}?)[*_]*\s*(?::\s*(?P<text>\S.*)|)$", re.I)
_TIMED = re.compile(rf"^\s*[*_]*(?:\[?(?P<clock>{_CLOCK})\]?\s*[-–|]?\s*(?P<who>[A-Z][^:|\n]{{0,40}}?)|(?P<who2>[A-Z][\w .'()-]{{1,40}}?)\s+\[?(?P<clock2>{_CLOCK})\]?)[*_]*\s*(?::\s*(?P<text>\S.*)|)$")
_DAYLINE = re.compile(rf"^[\s=*#_–-]*(?:(?:Mon|Tue|Wed|Thu|Fri|Sat|Sun)[a-z]*,? )?(?P<day>{_STAMP})[\s=*#_–:-]*$", re.I)


def _tidy(text: str) -> str:
    """Headings that people make by hand become headings, wrapped lines become one line, and "name ..... value" becomes "name: value"."""
    lines, out = [x.rstrip() for x in text.split("\n")], []
    block: list[tuple[str, list[str]]] = []

    def flush() -> None:
        if len(block) >= 3:
            out.extend("| " + " | ".join(c) + " |" for _, c in block)
        else:
            out.extend(line for line, _ in block)
        block.clear()
    for i, line in enumerate(lines):
        plain, after = line.strip(), lines[i + 1].strip() if i + 1 < len(lines) else ""
        before = lines[i - 1].strip() if i else ""
        cells = [c for c in re.split(r"\t+| {2,}", plain) if c]
        if len(cells) >= 3 and not plain.startswith(("|", "#", "[", "-", "*")) and (not block or len(cells) == len(block[0][1])) and max(map(len, cells)) <= 60:
            block.append((line, cells))
            continue
        flush()
        if re.fullmatch(r"[=\-~]{3,}", plain) and out and before and len(before) <= 70 and not before.startswith("|") and not re.search(r"[.!?]$", before) and not _MAIL.match(before):
            out[-1] = "## " + before.strip("# ")          # a title that is underlined
            continue
        if m := re.fullmatch(r"(?:\*\*|__)(.{2,60}?)(?:\*\*|__):?", plain):
            line = "### " + m[1].strip(": ")
        elif re.fullmatch(r"[A-Z][A-Z0-9 &/,'()-]{3,60}", plain) and not before and len(re.findall(r"[A-Z]", plain)) >= 4:
            line = "## " + plain.capitalize()
        elif re.fullmatch(r"(?:\d{1,2}[.)]?\s+)?[A-Z][\w &/,'()-]{2,48}:?", plain) and not before and after and not re.match(r"[-*•]|\d+[.)]", plain) and len(plain.split()) <= 7 and (len(after) > len(plain) or re.match(r"[-*•]", after)) and not _MAIL.match(plain) and not re.match(r"(?:hi|hello|dear|thanks|regards|best|cheers|kind|morning|all)\b", plain, re.I):
            line = "### " + plain.strip(": ")
        elif re.search(r"\w\s*\.{4,}\s*\S", plain):
            line = re.sub(r"\s*\.{4,}\s*", ": ", plain, count=1)
        elif out and out[-1].strip() and re.match(r"[a-z(£]", plain) and not out[-1].startswith(("#", "|")) and not re.search(r"[.:;!?]$", out[-1].strip()) and len(out[-1].strip()) > 40 and not _MAIL.match(out[-1]):
            out[-1] = out[-1].rstrip() + " " + plain          # wrapped by hand
            continue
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
            now["lines"].append(line.strip())
    return [{**c, "text": "\n".join(c.pop("lines"))} for c in out if c["lines"]]


def _posts(text: str) -> list[dict]:
    """An export of a chat: every message with its day. Some programs write the day once and then only the time."""
    lines, out, channel, day = text.split("\n"), [], "", ""
    stamped, timed = sum(bool(_POST.match(x)) for x in lines), sum(bool(_TIMED.match(x)) for x in lines) if any(_DAYLINE.match(x) for x in lines) else 0
    if stamped < 3 and timed < 3:
        return []
    for line in lines:
        if m := re.match(r"^[\s=*]*(?:channel:?\s*)?#([a-z][\w-]*)[\s=*]*$", line, re.I):
            channel = "#" + m[1]
        elif stamped >= 3 and (m := _POST.match(line)) or stamped < 3 and (m := _TIMED.match(line)):
            g = m.groupdict()
            when = g.get("day") or day
            out.append({"no": "", "heading": " ".join(filter(None, (channel, when, (g.get("who") or g.get("who2") or "").strip()))), "chapter": "", "page": 0, "lines": [g["text"]] if g.get("text") else [], "day": when})
        elif stamped < 3 and (m := _DAYLINE.match(line)):
            day = m["day"]
        elif out and line.strip():
            out[-1]["lines"].append(line.strip())
    return [{**c, "text": "\n".join(c.pop("lines"))} for c in out if c["lines"]]


def _diary(text: str) -> list[dict]:
    """Entries that begin with their day: "14/02/2023  Both firewalls installed.", "## 18 Nov 2026"."""
    out: list[dict] = []
    for line in text.split("\n"):
        m = re.match(rf"^\s*(?:[-*•#]+\s*)?[*_]*(?P<day>{_STAMP})[*_]*\s*(?:[-–:|]\s*)?(?P<text>.*)$", line, re.I)
        if m and days(m["day"]):
            out.append({"no": "", "heading": m["day"], "chapter": "", "page": 0, "lines": [m["text"].strip()] if m["text"].strip() else [], "day": m["day"]})
        elif out and line.strip():
            out[-1]["lines"].append(line.strip("# "))
        elif line.strip():
            out.append({"no": "", "heading": "", "chapter": "", "page": 0, "lines": [line.strip("# ")]})
    dated = [c for c in out if c.get("day")]
    return [{**c, "text": "\n".join(c.pop("lines"))} for c in out if c["lines"]] if len(dated) >= 3 and len(dated) >= len(out) * .7 else []


def _mails(text: str) -> list[str]:
    """Several mails in one file, one below the other: each begins with its own few header lines."""
    lines, starts, last = text.split("\n"), [], -9
    heads = [i for i, line in enumerate(lines) if _MAIL.match(line)]
    for i in heads:
        if i - last > 2:
            starts.append(i)
        last = i
    starts = [s for s in starts if sum(s <= i < s + 7 for i in heads) >= 2]
    if len(starts) < 2:
        return []
    return ["\n".join(x for x in lines[a:b] if not re.fullmatch(r"\s*[-=_*#]{3,}\s*", x)).strip() for a, b in zip(starts, [*starts[1:], len(lines)])]


def read(doc_id: str, name: str, text: str, source: str = "") -> Paper:
    """A file as text (Markdown headings and tables) -> its units."""
    text = re.sub(r"(?<=\d) 00:00:00(?=\s*\|)", "", text)            # days in Excel come with a time
    sheet = name.lower().endswith((".xlsx", ".csv"))
    if not sheet:
        text = _tidy(text)
    info = regulation.parse(text, name)
    stem = re.sub(r"\.\w{2,5}$", "", name)
    title = info["title"]
    if len(title) > 60 or sheet or title.startswith(("(", "-", "=", "[")) or _MAIL.match(title) or title == name or _DAYLINE.match(title) or "|" in title or re.fullmatch(r"[\w&'., -]+ (?:ltd|limited|llp|plc|gmbh|inc)\.?", title, re.I):          # the name of the company at the top of every paper is no title
        title = regulation.base_title(stem.replace("_", " ")) or stem
    title = re.sub(r"\s*[(\[](?:draft|version|v\d)[^)\]]*[)\]]", "", title, flags=re.I).strip() or stem
    top = [x.strip() for x in text.strip().split("\n")[:12] if x.strip()][:8]
    draft = bool(_DRAFT.search(stem) or top and _DRAFT.search(top[0]) or any(_DRAFT_LINE.match(x) for x in top))
    found, plain = tables(text)
    paper = Paper(doc_id, name, title, info["version"] if len(info["version"]) <= 12 else "", info["effective"], [], draft=draft, source=source, text=text)
    year = max((d.year for d in days(text)), default=None)
    mail = len(_MAIL.findall(plain[:1500])) >= 2
    named = f"{stem} {title}".replace("_", " ")
    rule_ = bool(_REGULATION.search(named)) and not re.search(r"\b(?:group policy|GPO)\b", named, re.I)
    base = "notice" if mail else "contract" if _CONTRACT.search(named) and not re.search(r"\bconditions of use\b", named, re.I) else "rule" if rule_ and not re.search(r"\breview (?:meeting|minutes)\b", named, re.I) else "record" if _RECORD.search(named) else \
        "setting" if _SETTING.search(named) else "notice" if _NOTICE.search(named) else "ledger" if sheet else "rule"
    parsed = regulation.parse(plain, name)["clauses"] if found else info["clauses"]
    if len(re.findall(r"(?m)^#{1,4}\s", plain)) >= 2 and not any("." in c["no"] for c in parsed) and not re.search(r"(?m)^## p\.\d+$", plain):
        parsed = _markdown(plain)
    dated = _posts(plain) if not sheet else []          # a chat
    bundle = [] if dated or sheet else _mails(plain)
    if dated:
        base, mail, paper.title = "notice", False, regulation.base_title(stem.replace("_", " ")) or stem
    elif bundle:
        base, mail, parsed = "notice", True, [{"no": "", "heading": "", "chapter": "", "page": 0, "text": t} for t in bundle]
    elif not mail and not sheet and (dated := _diary(plain)):
        base = "record"
    parsed = dated or parsed
    if mail and not bundle:       # one mail is one thing: its date belongs to all of it
        parsed = [{"no": "", "heading": "", "chapter": "", "page": 0, "text": plain.strip()}]
    held = days("\n".join(plain.split("\n")[:12])) or days(stem.replace("_", " "))          # the day that stands at the top of minutes or of a report
    for c in parsed:
        body = c["text"].strip()
        if not body:
            continue
        own, label = base, regulation.label(c)
        if mail and (subject := re.search(r"(?m)^[*_>\s]*Subject[*_]*\s*:\s*(.+)$", body, re.I)):
            label = subject[1].strip()[:60]
        when = days(c["day"], year) if c.get("day") else days(c["heading"], year)
        said = _sentences(body, own, bool(_PLANS.search(c["heading"])))
        if own == "rule":          # a page of a wiki can hold rules, notes and minutes one after the other
            done, rules = sum(k == DONE for _, k in said), sum(k == RULE for _, k in said)
            if when or done > rules and days(body):
                own = "record"
        if own == "notice" and not when and (sent := re.search(r"(?mi)^[*_>\s]*(?:Date|Sent)[*_]*\s*:\s*(.+)$", body)):
            when = days(sent[1])
        if own in ("record", "setting") and not when:
            when = held[:1] or days(body)[-1:]
        paper.units.append(Unit(doc_id, name, label, body, own, f"{title} {stem} {c['chapter']} {c['heading'] or (label if mail else '')}", day=max(when) if when and own in ("record", "notice", "setting") else None, draft=draft, source=source, sentences=said, year=year))
    clauses = {c["no"]: c for c in parsed if c["no"]}
    for heading, columns, rows in found:
        if not rows and len(columns) < 2:
            continue
        near = next((c for c in parsed if c["heading"] and c["heading"] in heading), None) or (clauses.get(m[1]) if (m := re.search(r"\b(?:section|clause)\s+(\d+(?:\.\d+)*)", heading, re.I)) else None)
        kind = _table_kind(f"{named} {heading}", columns, rows)
        body = "\n".join(" / ".join(c for c in r if c) for r in [columns, *rows])
        when = [d for r in rows for c in r for d in days(c)] if kind == "record" else held[:1]
        paper.units.append(Unit(doc_id, name, heading or title, body, kind, f"{title} {stem} {heading}", columns, rows, max(when) if when else None, draft, source, [], f" {near['heading']} {near['text'][:160]}" if near else "", year))
    for u in paper.units:
        if not u.rows and (re.search(r"\b(?:scope|who (?:this|it) (?:is for|covers|applies)|application|coverage)\b", u.label, re.I) or re.search(r"\b(?:this|the) (?:policy|procedure|document|handbook|guide|standard)\b[^.\n]{0,40}\b(?:appl(?:y|ies) to|covers?|is for)\b", norm(u.text), re.I)):
            paper.people += "\n" + u.text
    return paper


_HOLE = re.compile(r"^[(\[]?(?:unknown|to be (?:confirmed|checked|found)|tb[cd]|not (?:known|recorded|checked|sure|yet)|ask \w+|\?+.*|.{0,24}\?|pending|to check|find out|don'?t know|no idea)\b.{0,24}[)\]]?$", re.I)


def filled(value: str) -> bool:
    value = norm(value).strip()
    return value.lower() not in BLANK and not _HOLE.match(value) and not value.endswith("??")
