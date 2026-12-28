"""Checks that need no AI at all: totals, overdue tasks, dates. Used by the night analysis,
and the whole report when no model is installed."""
from __future__ import annotations

import calendar
import re
import unicodedata
from datetime import date
from decimal import Decimal

from ai_core import dates
from ai_core.words_en import MONTH, month

# ---------------------------------------------------------------- tables and totals
# "Total Fitness Ltd" is a customer: after "Total" come small letters, brackets or one of these words
_TOTAL = re.compile(r"^(?:(?:grand|overall|final|net|gross|running) )?totals?(?: (?:(?-i:[a-z]).*|\(.*\)|(?:costs?|amounts?|spend|sales|value|hours|budget|income|expenses|incl|excl|due|payable|to pay)\b.*))?$|^(?:sum|overall|all ?together|in total)$|^(?:総?合計|総計|計|合计|总计)$", re.I)
_SUBTOTAL = re.compile(r"^sub[ -]?totals?\b|小計|小计", re.I)
_NO_SUM = re.compile(r"\b(?:average|avg|mean|rate)\b|%", re.I)         # figures that nobody adds up
_NOTHING = re.compile(r"[-–—]?|nil|none", re.I)


def _num(cell: str) -> Decimal | None:
    """"£1,240.50" -> 1240.50; "(120)" and "-£120" -> -120; an empty cell or a dash -> 0; other text -> None"""
    text = re.sub(r"[\s,*_£$€¥円]|\bGBP\b", "", unicodedata.normalize("NFKC", cell)).replace("\u2212", "-")
    if _NOTHING.fullmatch(text):
        return Decimal(0)
    if m := re.fullmatch(r"\((\d+(?:\.\d+)?)\)|[–-](\d+(?:\.\d+)?)", text):
        return -Decimal(m[1] or m[2])
    return Decimal(text) if re.fullmatch(r"\d+(?:\.\d+)?", text) else None


def _cells(line: str) -> list[str]:
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _is_rule(cells: list[str]) -> bool:
    return all(re.fullmatch(r":?-+:?", c) for c in cells)


def tables(text: str) -> list[list[list[str]]]:
    found, rows = [], []
    for line in [*text.splitlines(), ""]:
        if line.strip().startswith("|"):
            if not _is_rule(cells := _cells(line)):
                rows.append(cells)
        elif rows:
            found.append(rows)
            rows = []
    return found


def _label(row: list[str]) -> str:
    """The first cell with something in it: on invoices "Total" often stands in the third column."""
    return next((c for c in row if c), "").strip("*_: ")


def check_totals(text: str) -> list[dict]:
    """Every column with a total row is added up again. A total may stand for the whole table or for the part since the last total."""
    out = []
    for rows in tables(text):
        header, body = rows[0], rows[1:]
        kinds = ["total" if _TOTAL.match(_label(r)) else "sub" if _SUBTOTAL.search(_label(r)) else "" for r in body]
        for t, row in enumerate(body):
            if not kinds[t]:
                continue
            since = next((i + 1 for i in range(t - 1, -1, -1) if kinds[i]), 0)
            for col, cell in enumerate(row):
                heading = header[col] if col < len(header) else ""
                if not re.search(r"\d", cell) or (written := _num(cell)) is None or _NO_SUM.search(heading):
                    continue
                parts = [(i, _num(r[col]) if col < len(r) else Decimal(0)) for i, r in enumerate(body[:t]) if not kinds[i]]
                parts = [(i, -abs(n) if n is not None and re.match(r"less\b", _label(body[i]), re.I) else n) for i, n in parts]
                sums = [sum(p, Decimal(0)) for p in ([n for _, n in parts], [n for i, n in parts if i >= since]) if len(p) > 1 and None not in p]
                if not sums:
                    continue
                total = min(sums, key=lambda s: abs(s - written))
                out.append({"column": heading or str(col + 1), "written": str(written), "computed": str(total), "ok": written == total, "difference": str(written - total)})
    return out


# ---------------------------------------------------------------- tasks with a deadline
_YEAR = r"\d{4}|['’]\d{2}|[23]\d(?! ?(?:am|pm|o'clock|[:.]\d)|\d)"
_WEEKDAY = r"(?:(?:mon|tue|wed|thu|fri|sat|sun)[a-z]*\.?,? )?"
_DAY = (rf"{_WEEKDAY}(?:the )?(?P<day>\d{{4}}-\d{{1,2}}-\d{{1,2}}|\d{{1,2}}(?:st|nd|rd|th)?(?: of)?[ -]?{MONTH}(?:,?[ -](?:{_YEAR}))?|{MONTH} \d{{1,2}}(?:st|nd|rd|th)?\b(?:,? \d{{4}})?"
        rf"|\d{{1,2}}[/.]\d{{1,2}}[/.](?:\d{{4}}|\d{{2}})\b|\d{{1,2}}/\d{{1,2}}(?![\d/])|(?:the )?end of (?P<end>{MONTH})(?: (?P<end_year>\d{{4}}))?)")
_DAY_ONLY = re.compile(_DAY, re.I)
_TIME = r"(?:(?:\d{1,2}(?:[.:]\d{2})? ?(?:am|pm)|\d{1,2}[:.]\d{2}|noon|midday|midnight|close of (?:business|play)|cob|lunchtime|the end of|end of day|eod)\b,? ?(?:on )?)?"
_BY = re.compile(rf"\b(?:(?:due|deadline|target date|finish date|closing date|cut-off(?: date)?)\b[^.;\n]{{0,50}}?|(?:by|before|no later than|not later than|ready for|(?:have|has|got) (?:until|till))[: ]+(?:latest )?){_TIME}{_DAY}", re.I)
_LATEST = re.compile(rf"{_DAY},? (?:at the (?:very )?latest|latest)\b", re.I)
_MOVED = re.compile(rf"\b(?:now|(?:moved|extended|postponed|changed|put back|pushed back)\b[^.;\n]{{0,40}}? ?(?:to|until)|new date:?|new deadline:?) (?:due )?(?:by |on )?{_DAY}", re.I)
_AT_THE_END = re.compile(rf"(?P<on>\bon )?{_DAY}[).\s*_]*$", re.I)
_CHECKBOX = re.compile(r"^\s*[-*•]?\s*\[[ xX]\]")
_STILL_TO_DO = re.compile(r"\b(?:to|will|shall|must)\b", re.I)
# In running text a date counts only in a sentence that says what somebody has to do: "Imran still has to sign it by 23/12", "Lewis to write a notice by 15 Feb",
# "Please send me your dates by 8 January", "Deadline for the application: 5 February". Not "The parcel will arrive by 5 January".
_NO_TASK = r"(?!be (?:back|here|ready|finished|open|closed|with us)|arrive|come|open|reopen|close|start|begin|end|last|run out|expire)"
_MUST = re.compile(rf"\b(?:must|shall|(?:should|will|would) {_NO_TASK}|needs?\b|(?:has|have|had|is|are|was|were|asked|agreed|promised|remember|(?:don't|do not) forget) to|(?:can|could|would) (?:you|everyone|somebody|someone)|make sure|please|deadline|due|closing date|cut-off|latest)\b"
                   r"|^\W*(?-i:[A-Z][\w'’-]+,? (?:(?:and|&) )?){1,4}to (?-i:[a-z])"
                   r"|^\W*(?:send|return|hand|give|check|book|order|complete|fill|reply|let|sign|pay|submit|put|tell|ask|bring|collect|finish|renew|update|print|post|email|ring|call|get|find|write|clear|move|confirm|arrange|prepare|remind|chase|cancel|upload|replace|register|apply)\b", re.I)
_REPEATED = re.compile(r"\b(?:every|each) (?:year|month|quarter|week|spring|summer|autumn|winter|january|april|christmas)\b|\b(?:monthly|quarterly|annually)\b", re.I)          # a rule, not a task
_DID = (r"(?:paid|sent|fixed|ordered|booked|signed|resolved|delivered|received|cancelled|submitted|returned|replaced|repaired|collected|renewed|updated|printed|posted|emailed|filed|bought|installed|cleared|checked|counted|confirmed|arranged|written|put up|"
        r"dealt with|taken care of|handed (?:in|over|out))")
_DONE = re.compile(r"^\s*(?:[-*•]\s*)?\[x\]|~~|[✓✔☑]|(?<!not )\b(?:has|have|had|is|are|was|were) already\b|(?:^|[(\[|–—:;,.*-]\s*|\b(?:now|already|all|been|is|are|was) )(?:done|completed?|finished|closed|sorted)\b(?! (?:by (?!\w+ on\b)|before|the|all|an?|your|our)\b)|"
                   rf"(?:^|[(\[|–—:;,.*-])\s*{_DID}\b(?=\s*(?:$|[.,;)|]|on\b|\d|today|yesterday|last|this))|\b(?:has|have)(?: now| all| both)* been {_DID}\b|\b(?:did|got) (?:this|that|it|so)\b|\bwent out (?:on|yesterday|last|this)\b|完了|済み?[)）]|対応済|已完成", re.I)
_NOT_DONE = re.compile(r"\b(?:not|to be|half|partly|nearly|almost|yet to be)(?: yet)?(?: been)? (?:done|complete|finished|closed|sorted)|\bincomplete|\bstill (?:has|have|needs?|to|open|waiting|outstanding|not)\b|\bnot started\b|\bin progress\b", re.I)
_CARRIES_ON = re.compile(r"(?:this|that|it|these|they|she|he|both|all|now|already|done|sorted|finished|completed?)\b", re.I)          # "Karen to clear the store by 20 December. That has been done."
_TODO_LINE = re.compile(r"^\s*(?:[-・*•]?\s*\[[ x]\]|[-*•](?=\s)|・|\d+[.)．）](?!\d)|\d+(?:\.\d+)+(?=\s)|\**action(?: point)?s?\b[^:|]{0,20}(?::\**|\s[–-]\s))\s*", re.I)
_TODO_PART = re.compile(r"^(?:actions?|action (?:points|items|list|log)|to[ -]?do(?:s| list)?|tasks?|next steps|follow[ -]?ups?|who does what)\b", re.I)
_DUE_COLUMN, _DATE_COLUMN = re.compile(r"\bdue\b|deadline|by when|(?<!written )(?<!approved )(?<!prepared )(?<!checked )(?<!agreed )(?<!paid )\bby$|target|期限|締切", re.I), re.compile(r"^(?:date|when)\b", re.I)
_TASK_COLUMN, _WHO_COLUMN = re.compile(r"\b(?:action|task|to[ -]?do)s?\b|宿題|作業", re.I), re.compile(r"\b(?:who|owner|status|responsible|lead)\b", re.I)
_DONE_COLUMN = re.compile(r"^(?:done|completed?|finished)\b", re.I)
_JA_DATE = re.compile(r"(?:(\d{4})\s*[年/\-.]\s*)?(\d{1,2})\s*[月/\-]\s*(\d{1,2})\s*日?")
_JA_DUE = re.compile(r"(?:期限|締め?切り?|截止)\s*[:：は]?\s*|まで(?:に)?")


def _near(month_: int, day_: int, base: date) -> date | None:
    """A date without a year, written in a text of the day ``base``. In the minutes of December, "8 January" is next year."""
    for year in (base.year, base.year + 1, base.year - 1):
        try:
            found = date(year, month_, day_)
        except ValueError:
            continue
        if -60 <= (found - base).days <= 305:
            return found
    return None


def _read_day(m: re.Match, base: date) -> date | None:
    if m["end"]:
        found = date(int(m["end_year"]), month(m["end"]), 1) if m["end_year"] else _near(month(m["end"]), 28, base)
        return found and found.replace(day=calendar.monthrange(found.year, found.month)[1])
    text = m["day"]
    if full := dates.day(text):
        return date.fromisoformat(full)
    if short := re.fullmatch(r"(\d{1,2})/(\d{1,2})", text):
        return _near(int(short[2]), int(short[1]), base)
    found = dates.day(text, 2028)           # a leap year, so that 29 February can be read
    return found and _near(int(found[5:7]), int(found[8:]), base)


def _japanese(line: str, base: date) -> date | None:
    """期限：12月18日, 12月25日まで"""
    if not _JA_DUE.search(line) or not (found := list(_JA_DATE.finditer(line))):
        return None
    y, mo, d = found[-1].groups()
    try:
        return date(int(y), int(mo), int(d)) if y else _near(int(mo), int(d), base)
    except ValueError:
        return None


def _deadline(line: str, base: date, listed: bool) -> date | None:
    """The date by which something has to be done. ``listed``: the line stands under "Actions", where a date at the end is enough."""
    first = _BY.search(line)
    last = _AT_THE_END.search(line) if listed else None
    if last and last["on"] and not _STILL_TO_DO.search(line):          # "Helen signed off the budget on 10 December"
        last = None
    m = first and _MOVED.search(line) or first or _LATEST.search(line) or last
    return _read_day(m, base) if m else _japanese(line, base)


def _written_on(text: str, today: date) -> date:
    """The first full date of a document is nearly always its own."""
    m = re.search(dates.ANY, text)
    found = dates.day(m.group()) if m else None
    return date.fromisoformat(found) if found else today


def _column(header: list[str]) -> int | None:
    """Where the deadline stands in a table of tasks. "Date" alone is only a deadline beside a column for the task or for who does it, not in a list of expenses."""
    due = next((i for i, h in enumerate(header) if _DUE_COLUMN.search(h)), None)
    if due is None and any(_TASK_COLUMN.search(h) or _WHO_COLUMN.search(h) for h in header):
        due = next((i for i, h in enumerate(header) if _DATE_COLUMN.search(h)), None)
    return due


def find_due(text: str, today: date) -> list[dict]:
    """Tasks with a deadline: list items, "Action:" lines, rows of a table with a column for the deadline, and sentences that say who has to do something."""
    base, out, listed, header = _written_on(text, today), [], False, []

    def add(line: str, due: date | None, done: bool) -> None:
        if due:
            days = (due - today).days
            out.append({"line": line, "due": due.isoformat(), "days": days, "state": "done" if done else "overdue" if days < 0 else "soon" if days <= 7 else "open"})

    for raw in text.splitlines():
        line = unicodedata.normalize("NFKC", raw)
        if line.lstrip().startswith("|"):
            cells = _cells(line)
            if not header:
                header = cells
            elif not _is_rule(cells) and (col := _column(header)) is not None and col < len(cells):
                m = _DAY_ONLY.search(cells[col])
                add(" · ".join(c for i, c in enumerate(cells) if c and i != col), _read_day(m, base) if m else _japanese(f"期限 {cells[col]}", base), any(_DONE.search(c) and not _NOT_DONE.search(c) or i < len(header) and _DONE_COLUMN.search(header[i]) and c.lower() in ("yes", "y", "x") for i, c in enumerate(cells)))
            continue
        header = []
        if heading := re.match(r"#{1,6}\s+(?:\d+[.)]?\s*)?(.+)", line):
            listed = bool(_TODO_PART.match(heading[1]))
        elif listed or _TODO_LINE.match(line):
            if not _REPEATED.search(line):
                add(_TODO_LINE.sub("", raw).strip(), _deadline(line, base, listed or bool(_CHECKBOX.match(line))), bool(_DONE.search(line)) and not _NOT_DONE.search(line))
        else:
            sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z])", line.strip())
            for i, sentence in enumerate(sentences):
                if _MUST.search(sentence) and not _REPEATED.search(sentence):
                    told = " ".join([sentence, *(x for x in sentences[i + 1:i + 2] if _CARRIES_ON.match(x))])
                    add(sentence, _deadline(sentence, base, False), bool(_DONE.search(told)) and not _NOT_DONE.search(told))
    return out
