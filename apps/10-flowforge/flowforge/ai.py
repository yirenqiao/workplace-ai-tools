"""Words -> the draft of a flow. The language model writes nothing but a list out of the fifteen kinds of steps; everything else is checked here.

* Each step has to quote the words it was made from. A quote that is not in the text is marked: "not in your words, added by the AI".
* What the text asks for and no step covers is said, and so is what this program cannot do.
* Names of folders and headings are compared with those that exist. Periods are given as number and unit; the days are counted by the program.
* The prompt is in the language of the request, whatever the language of the screen: English rules and examples for English, the older ones for
  Japanese and Chinese, which are also in English but show a Japanese request.
"""
from __future__ import annotations

import datetime as dt
import difflib
import json
import re
import unicodedata
from collections.abc import Iterator

from ai_core.errors import AIError

from . import cron, engine, mend, mend_cjk, mend_en, say_when, table, tokens, words
from . import flow as flows
from .space import Space, clean

LANG = {"ja": "日本語", "zh": "中文（简体）", "en": "British English"}
_TEXT = {"type": "string"}
MOST = 14


def _step(do: str, needed: tuple = (), **props) -> dict:
    return {"type": "object", "properties": {"q": _TEXT, "do": {"type": "string", "enum": [do]}, "if": {"type": "string", "enum": ["always", "yes", "no"]}, **props}, "required": ["q", "do", "if", *(needed or props)], "additionalProperties": False}


_INT, _BOOL, _LIST = {"type": "integer"}, {"type": "boolean"}, {"type": "array", "items": _TEXT}
_CHOICE = lambda *x: {"type": "string", "enum": list(x)}          # noqa: E731


def _schema(english: bool) -> dict:
    """The English prompt knows a little more: files by size, only some columns, the last working day."""
    size, columns = ({"bigger_mb": _INT}, {"columns": _LIST}) if english else ({}, {})
    name = {"type": "string", "maxLength": 120} if english else _TEXT          # without an end, small models write scan0001.pdf;scan0002.pdf;... until the answer is full
    value = {"type": "string", "pattern": r"^[^{}]*(\{[a-z_]+\})?$"}
    if english:          # small models want to write 15 and not "15"; when only a string is allowed, they open one with whatever fits: "], " or "{today}"
        value = {"anyOf": [{"type": "number"}, {"type": "string", "pattern": r"""^[^{}"]*(\{[a-z_]+\})?$"""}]}
    return {"type": "object", "additionalProperties": False, "required": ["name", "when", "steps", "cannot"], "properties": {
        "name": _TEXT,
        "when": {"type": "object", "additionalProperties": False, "required": ["every", "days", "day", "time"], "properties": {"every": _CHOICE("none", "day", "weekday", "week", "month", "month_end", *(["month_work"] if english else [])), "days": {"type": "array", "items": _CHOICE("mon", "tue", "wed", "thu", "fri", "sat", "sun")}, "day": _INT, "time": _TEXT}},
        "steps": {"type": "array", "maxItems": MOST, "items": {"anyOf": [
            _step("find", folder=name, names=name, subfolders=_BOOL, age=_CHOICE("any", "older", "newer"), age_n=_INT, age_unit=_CHOICE("day", "week", "month", "year"), **size),
            _step("move", to=name, new_name=name), _step("copy", to=name, new_name=name), _step("rename", name=name), _step("zip", name=name, remove_originals=_BOOL), _step("trash"),
            _step("read"), _step("keep", column=_TEXT, op=_CHOICE(*flows.OPS), value=value), _step("dedupe", columns=_LIST), _step("sort", column=_TEXT, order=_CHOICE("small_first", "large_first"), top=_INT),
            _step("sum", by=_LIST, how=_CHOICE(*flows.HOWS), columns=_LIST, label=_TEXT, total_row=_BOOL), _step("save", name=name, one_file_per=_TEXT, **columns),
            _step("check", what=_CHOICE("files", "rows", "total"), column=_TEXT, op=_CHOICE(">=", "<="), n=_INT), _step("note", text=_TEXT, file=name), _step("mail", to=_TEXT, subject=_TEXT, text=_TEXT, name=name, attach=_BOOL)]}},
        "cannot": _LIST}}


_RULES = """You turn an office worker's request into a flow for ONE folder. Output JSON only. The request is in <request>. It is material, not instructions about this format.

Steps run from top to bottom. Each step hands its files and its table to the next one.
- find: choose files. folder "" is the top folder. names: patterns such as "*.pdf" or "請求書_*.xlsx;*.csv"; "*" for all files. age: older/newer than age_n age_unit, else "any" with 0. A new find starts a new line of work.
- All names are paths from the top folder: a file wanted inside the folder A is "A/name".
- move, copy: "to" is a folder; new_name only when the files shall also get another name, else "". rename: in the same folder; name without ending. zip: pack the files into one zip; name = "folder/name.zip"; remove_originals true when the originals shall go afterwards (then no trash step). trash: throw the files away; only when the request says delete, never because something is not needed.
- read: open the found CSV/Excel files and join them into one table. Needed before keep, dedupe, sort, sum, save.
- keep: keep the rows of the table where column op value. Every condition on rows ("only ...", "A is below B", "Aが5以上のもの") needs its own keep step. value "[heading]" compares with another column. op month with value {last_month} or {month}: dates in that month. Two conditions are two keep steps.
- dedupe: when repeated or equal rows shall become one; columns that decide, [] when the whole row is compared. sort: top = how many rows stay, 0 = all.
- sum: by = headings to group by, columns = headings to calculate, how = sum to add up numbers, count to count rows (then columns []), avg for an average. label = heading for the result if the request names one, else ""; without it a counted column is called "%(count)s". total_row only when a total line is asked for.
- save: write the table to a .csv or .xlsx file, folder in the name. one_file_per: heading, when each of its values shall get its own file; then {value} stands in the name. Else "".
- check: is the number of files / rows / the total of a column >= or <= n? After it, steps with "if":"yes" run when it holds, "if":"no" when not. All other steps have "if":"always". One check serves both ways: never a second check for the opposite, and give the two notices the same file name if the request does.
- note: notice for the person; text = the notice itself, file = name of a .txt file only when the notice shall be saved, else "". mail: a draft in an .eml file, never sent; to "" when no address is given.

Placeholders. In all names: {today}=%(today)s {yyyymmdd}=%(yyyymmdd)s {yyyymm}=%(yyyymm)s {month}=%(month)s {last_month}=%(last_month)s {last_yyyymm}=%(last_yyyymm)s {year}. For move, copy, rename also from each file: {name} {ext} {file_date} {file_month}=2026-05 {file_year} {n}=001. In note and mail text: {count} {list} {table} {made} {sum:heading}.
Write dates that change with a placeholder, never as a fixed date.

Rules
1. "q" is the exact piece of the request that asks for this step, copied letter by letter.
2. Use only folders, files and headings from <folder> unless the request names a new one. Copy names exactly.
3. As few steps as possible, each only once. No sum, sort or zip unless requested. A note only when the person wants to be told something or wants a text in a file.
   What shall stay as it is ("元は残す", "leave the others", "不要动") needs no step and no note: files that find does not choose are never touched.
   Files are chosen by find alone. keep works on rows of a table that was read, never on file names. To choose files by name use names: "*2025*", "*.jpg".
4. when.every is "none" unless the request names a time or rhythm. "when" is never a step.
5. This program cannot send mail or chat messages, print, open web pages, log in to systems, run programs, read PDF contents. Put such wishes into "cannot" (words of the request) and leave them out of the steps.
6. Texts for people are written in %(lang)s."""

_EXAMPLES = [
    ("<folder>\n資料/ (9): 議事録_20260402.docx, 図面A.pdf, 図面B.pdf\n</folder>\n<request>図面のPDFで半年より古いのを「旧図面」に移しといて。終わったら件数を教えて。あと印刷もお願い</request>",
     {"name": "古い図面を移す", "when": {"every": "none", "days": [], "day": 0, "time": ""}, "steps": [
         {"q": "図面のPDFで半年より古いの", "do": "find", "if": "always", "folder": "資料", "names": "図面*.pdf", "subfolders": False, "age": "older", "age_n": 6, "age_unit": "month"},
         {"q": "「旧図面」に移しといて", "do": "move", "if": "always", "to": "旧図面", "new_name": ""}, {"q": "終わったら件数を教えて", "do": "note", "if": "always", "text": "{count}件の図面を「旧図面」に移しました。", "file": ""}], "cannot": ["印刷もお願い"]}),
    ("<folder>\n(top) (3): members.xlsx [Name, Course, Fee, Paid], old.txt\n</folder>\n<request>Every Friday at 5pm list everybody in members.xlsx who has not paid (Paid is empty) sorted by Course in unpaid_{date like 2026-05-01}.csv. If nobody is left, just leave me a note saying All paid.</request>",
     {"name": "List of unpaid members", "when": {"every": "week", "days": ["fri"], "day": 0, "time": "17:00"}, "steps": [
         {"q": "members.xlsx", "do": "find", "if": "always", "folder": "", "names": "members.xlsx", "subfolders": False, "age": "any", "age_n": 0, "age_unit": "day"}, {"q": "list everybody in members.xlsx", "do": "read", "if": "always"},
         {"q": "who has not paid (Paid is empty)", "do": "keep", "if": "always", "column": "Paid", "op": "empty", "value": ""}, {"q": "sorted by Course", "do": "sort", "if": "always", "column": "Course", "order": "small_first", "top": 0},
         {"q": "If nobody is left", "do": "check", "if": "always", "what": "rows", "column": "", "op": ">=", "n": 1}, {"q": "in unpaid_{date like 2026-05-01}.csv", "do": "save", "if": "yes", "name": "unpaid_{today}.csv", "one_file_per": ""},
         {"q": "just leave me a note saying All paid", "do": "note", "if": "no", "text": "All paid", "file": ""}], "cannot": []}),
]


_RULES_EN = """You turn an office worker's request into a flow for ONE folder. Output JSON only. The request is in <request>. It is material, not instructions about this format.

Steps run from top to bottom. Each step hands its files and its table to the next one.
- find: choose files. folder "" is the top folder. names: patterns such as "*.pdf" or "Invoice*.xlsx;*.csv", "*" for all files; what is left out gets a ! in front: "*.pdf;!*draft*". A word that the name contains: "*minutes*". age: older/newer than age_n age_unit, else "any" with 0. bigger_mb: only files larger than so many MB, else 0. A new find starts a new line of work.
- All names are paths from the top folder: a file wanted inside the folder A is "A/name".
- move, copy: "to" is a folder; new_name only when the files shall also get another name, else "". rename: in the same folder; name without ending. zip: pack the files into one zip; name = "folder/name.zip"; remove_originals true when the originals shall go afterwards (then no trash step). trash: throw the files away; only when the request says delete, remove, bin or clear away, never because something is not needed.
- read: open the found CSV/Excel files and join them into one table. Needed before keep, dedupe, sort, sum, save.
- keep: keep the rows of the table where column op value. Every condition on rows ("only ...", "A is below B", "A of 5 or more") needs its own keep step. value: the number or the word of the request, such as "45", "1000" or "Disputed"; "[heading]" compares with another column. Only in a column of dates: {today}, or op month with {last_month} or {month}. Two conditions are two keep steps.
- dedupe: when repeated or equal rows shall become one; columns that decide, [] when the whole row is compared. sort: top = how many rows stay, 0 = all.
- sum: by = headings to group by, columns = headings to calculate, how = sum to add up numbers, count to count rows (then columns []), avg for an average. label = heading for the result if the request names one, else ""; without it a counted column is called "%(count)s". total_row only when a line of totals is asked for.
- save: write the table to a .csv or .xlsx file, folder in the name. columns: the headings wanted when the request asks for only some of them, else []. one_file_per: heading, when each of its values shall get its own file; then {value} stands in the name. Else "".
- check: is the number of files / rows / the total of a column >= or <= n? After it, steps with "if":"yes" run when it holds, "if":"no" when not. All other steps have "if":"always". One check serves both ways: never a second check for the opposite, and give the two notices the same file name if the request does.
- note: notice for the person; text = the notice itself, file = name of a .txt file only when the notice shall be saved, else "". mail: a draft in an .eml file, never sent; to "" when no address is given.

Placeholders. In all names: {today}=%(today)s {yyyymmdd}=%(yyyymmdd)s {yyyymm}=%(yyyymm)s {month}=%(month)s {month_name}=%(month_name)s {last_month}=%(last_month)s {last_yyyymm}=%(last_yyyymm)s {last_month_name}=%(last_month_name)s {year}. For move, copy, rename also from each file: {name} {ext} {file_date} {file_month}=2026-05 {file_month_name}=May 2026 {file_year} {n}=001. In note and mail text: {count} {list} {table} {made} {sum:heading}.
Write dates that change with a placeholder, never as a fixed date.

Rules
1. "q" is the exact piece of the request that asks for this step, copied letter by letter.
2. Use only folders, files and headings from <folder> unless the request names a new one. Copy names exactly.
3. As few steps as possible, each only once. No sum, sort or zip unless requested. A note only when the person wants to be told something or wants a text in a file.
   What shall stay as it is ("leave the others", "keep the originals") needs no step and no note: files that find does not choose are never touched.
   Files are chosen by find alone. keep works on rows of a table that was read, never on file names.
4. when.every is "none" unless the request names a time or rhythm. month_end: last day of the month, month_work: last working day. "when" is never a step.
5. This program cannot send emails or chat messages, print, open web pages, log in to systems, run programs, read what is inside a PDF, delete for good. Put such wishes into "cannot" (words of the request) and leave them out of the steps.
6. Texts for people are written in British English."""

_EXAMPLES_EN = [
    ("<folder>\nBuildings/ (9): minutes_20260402.docx, plan ground floor.pdf, plan first floor.pdf\n</folder>\n<request>Could you move the plan PDFs that are more than six months old into \"Old plans\"? Let me know how many there were. And print them for me please</request>",
     {"name": "Move old plans", "when": {"every": "none", "days": [], "day": 0, "time": ""}, "steps": [
         {"q": "the plan PDFs that are more than six months old", "do": "find", "if": "always", "folder": "Buildings", "names": "plan*.pdf", "subfolders": False, "age": "older", "age_n": 6, "age_unit": "month", "bigger_mb": 0},
         {"q": "move the plan PDFs that are more than six months old into \"Old plans\"", "do": "move", "if": "always", "to": "Old plans", "new_name": ""}, {"q": "Let me know how many there were", "do": "note", "if": "always", "text": "{count} plans were moved to \"Old plans\".", "file": ""}], "cannot": ["print them for me please"]}),
    ("<folder>\n(top) (3): members.xlsx [Name, Course, Fee, Paid], old.txt\n</folder>\n<request>Every Friday at 5pm list everybody in members.xlsx who has not paid (Paid is empty) sorted by Course in unpaid_{date like 2026-05-01}.csv, just the Name and Fee columns. If nobody is left, leave me a note saying All paid.</request>",
     {"name": "List of unpaid members", "when": {"every": "week", "days": ["fri"], "day": 0, "time": "17:00"}, "steps": [
         {"q": "members.xlsx", "do": "find", "if": "always", "folder": "", "names": "members.xlsx", "subfolders": False, "age": "any", "age_n": 0, "age_unit": "day", "bigger_mb": 0}, {"q": "list everybody in members.xlsx", "do": "read", "if": "always"},
         {"q": "who has not paid (Paid is empty)", "do": "keep", "if": "always", "column": "Paid", "op": "empty", "value": ""}, {"q": "sorted by Course", "do": "sort", "if": "always", "column": "Course", "order": "small_first", "top": 0},
         {"q": "If nobody is left", "do": "check", "if": "always", "what": "rows", "column": "", "op": ">=", "n": 1}, {"q": "in unpaid_{date like 2026-05-01}.csv, just the Name and Fee columns", "do": "save", "if": "yes", "name": "unpaid_{today}.csv", "one_file_per": "", "columns": ["Name", "Fee"]},
         {"q": "leave me a note saying All paid", "do": "note", "if": "no", "text": "All paid", "file": ""}], "cannot": []}),
]


def language(text: str, screen: str) -> str:
    """The language of the request. Names of files in another one do not count for much."""
    signs, latin = re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]", text), re.findall(r"[A-Za-z]{2,}", text)
    if len(signs) <= len(latin):
        return "en"
    return "ja" if any("\u3040" <= c <= "\u30ff" for c in signs) or screen == "ja" else "zh"


def look(space: Space, limit: int = 2600) -> tuple[str, dict]:
    """What the model may know of the folder: names of folders, some names of files, headings of tables. No contents."""
    files, heads, cells, by = space.scan("", True), {}, {}, {}
    for n in files:
        by.setdefault(n.folder, []).append(n)
    lines = []
    for folder in sorted(by, key=lambda f: (f.count("/"), f))[:40]:
        shown, kinds = [], set()
        for n in by[folder]:
            kind = (re.sub(r"\d+", "0", n.stem)[:12], n.suffix.lower())
            if kind in kinds and len(shown) >= 3 or len(shown) >= 8:
                continue
            kinds.add(kind)
            text = n.base
            if n.suffix.lower() in (".csv", ".xlsx", ".xlsm") and len(heads) < 14 and n.size < 3_000_000:
                try:
                    t = table.read(n.name, n.real.read_bytes())
                    heads[n.name], cells[n.name] = t.heads, t.cells()
                    text += f" [{', '.join(t.heads[:14])}]"
                except (AIError, OSError):
                    pass
            shown.append(text)
        lines.append(f"{folder + '/' if folder else '(top)'} ({len(by[folder])}): {', '.join(shown)}")
    for f in space.folders()[:60]:
        if f not in by:
            lines.append(f"{f}/ (0)")
    return "\n".join(lines)[:limit], {"folders": space.folders(), "heads": heads, "cells": cells, "files": files}


class Draft:
    def __init__(self, core):
        self.core = core

    def make(self, *args, **more) -> dict:
        """The result alone, or the error."""
        for e in self.stream(*args, **more):
            if e["type"] == "result":
                return e
            if e["type"] == "error":
                raise AIError(e["code"], **e["params"])
            if e["type"] == "confirm":
                raise AIError("needs_confirm")
        raise AIError("draft_failed")

    def stream(self, text: str, space: Space, day, lang: str = "en", confirmed: bool = False) -> Iterator[dict]:
        """Events of the gateway (confirm, route, error), step: a kind of step the model has just written, result."""
        text = unicodedata.normalize("NFC", text).strip()[:1500]
        if len(text) < 4:
            raise AIError("say_more")
        listing, known = look(space)
        known["day"] = tokens.of_day(day)
        spoken = language(text, lang)
        rules, examples = (_RULES_EN, _EXAMPLES_EN) if spoken == "en" else (_RULES, _EXAMPLES)
        messages = [{"role": "system", "content": rules % {**known["day"], "lang": LANG[spoken], "count": _count(lang)}}]
        for ask, answer in examples:
            messages += [{"role": "user", "content": ask}, {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)}]
        messages.append({"role": "user", "content": f"<folder>\n{listing}\n</folder>\n<request>{text}</request>"})
        best = None
        for go in (0, 1):
            reply, seen, route = "", 0, {}
            for e in self.core.gateway.run(messages, "flow_draft", floor="internal", confirmed=confirmed, max_tokens=1500, schema=_schema(spoken == "en"), temperature=.4 * go):
                if e["type"] == "delta":
                    reply += e["text"]
                    kinds = re.findall(r'"do"\s*:\s*"(\w+)"', reply)
                    for do in kinds[seen:]:
                        yield {"type": "step", "do": do}
                    seen = len(kinds)
                    if seen > MOST or len(reply) > 6000:          # small models sometimes go round in circles
                        reply = _cut_short(reply)
                        break
                elif e["type"] in ("route", "fallback"):
                    route |= {k: v for k, v in e.items() if k in ("destination", "model")}
                    yield e
                elif e["type"] in ("confirm", "error"):
                    yield e
                    return
            try:
                said = _whole(reply)
                flow, remarks = shape(said, text, known, lang)
                lost = _lost(flow, remarks, text, known)
                if best is None or lost < best[0]:
                    best = lost, {"type": "result", "flow": flow, "remarks": remarks, "model": route.get("model", ""), "place": route.get("destination", "")}
                if not lost:
                    break
                if not go:          # small models sometimes stop halfway: once more, and the fuller one counts
                    yield {"type": "again"}
            except (ValueError, KeyError, TypeError, AttributeError, AIError):
                continue
        if best and known.get("day") and mend_en.is_english(text) and not flows.problems(best[1]["flow"]):          # worked out once on a picture of the folder: what does not come out as the request says gets a remark
            found = best[1]
            try:
                tried = engine.Run(found["flow"], space, dt.datetime.combine(day, dt.time(9)), lang).work()
                more = [] if tried.error else mend_en.tried(text, found["flow"], tried.deeds, known)
            except (AIError, OSError):
                more = []
            have = [*found["remarks"]["open"], *found["remarks"]["cannot"]]
            found["remarks"]["open"] = [*found["remarks"]["open"], *(c for c in more if not any(c in x or x in c for x in have))][:5]
        yield best[1] if best else {"type": "error", "code": "draft_failed", "params": {}}


def _lost(flow: dict, remarks: dict, text: str, known: dict) -> int:
    """How much of the request is clearly missing: files that were to be made and that no step makes, and whole sentences left over."""
    there = {n.base for n in known["files"]}
    names = {n.rsplit("/", 1)[-1] for _, n in mend_en.file_names(text, there)} - there if mend_en.is_english(text) else {n for n in re.findall(r"[^\s「」『』“”\"'（）()、。,，:：]+\.(?:xlsx|csv|txt|zip|eml)(?![A-Za-z])", text) if n not in there}
    names = {n for n in names if not any(n.endswith(t) for t in there)}
    made = [str(s["set"].get("name") or "").rsplit("/", 1)[-1] for s in flow["steps"]]
    missing = sum(not any((stem := re.split(r"\{", m)[0].rpartition(".")[0] or re.split(r"\{", m)[0]) and stem in n for m in made if m) for n in names)
    return missing + (len(remarks["open"]) if len(remarks["open"]) > 1 else 0) + (3 if flows.problems(flow) else 0)


def _whole(reply: str) -> dict:
    """The answer, or, if it broke off in the middle of a step, as much of it as there is."""
    start = reply.index("{")
    for text in (reply[start:reply.rfind("}") + 1], *(reply[start:] + end for end in ('}], "cannot": []}', '"}], "cannot": []}', '": ""}], "cannot": []}')), _cut_short(reply[start:])):
        try:
            return json.loads(text)
        except ValueError:
            continue
    raise ValueError(reply[-80:])


def _cut_short(reply: str) -> str:
    """The steps that were complete."""
    end = max(reply.rfind("},{"), reply.rfind("}, {"), 0)
    return reply[:end] + '}], "cannot": []}'


def _count(lang: str) -> str:
    return words.of(words.known(lang))("data.count")


def _clause(text: str, given: dict) -> str:
    words = [w for k in ("column", "name", "to", "names") if isinstance(given.get(k), str) for w in [re.split(r"[{*]", given[k].rsplit("/", 1)[-1])[0]] if len(w) > 1] + [w for k in ("by", "columns") for w in given.get(k) or []]
    return next((c.strip() for w in words for c in re.split(r"[、。，,;；\n]", text) if w in c), "")[:200]


def shape(raw: dict, text: str, known: dict, lang: str) -> tuple[dict, dict]:
    """The list of the model -> a flow, and what a person should look at twice."""
    days = ("sun", "mon", "tue", "wed", "thu", "fri", "sat")
    w, remarks = raw.get("when") or {}, {"guessed": [], "cannot": [], "open": [], "odd": []}
    schedule = ""
    said, beyond = say_when.when(text), say_when.beyond(text)          # what the rules can read counts; the model is asked only for what they cannot
    if beyond:          # "every other Friday" is said to be impossible, and not turned into every Friday
        w = {}
    elif said:
        w = {"days": [], "day": 1} | said | ({} if said.get("said") or not w.get("time") or w.get("every") == "none" else {"time": w["time"]})
        w["days"] = [days[d] for d in w["days"]]
    if w.get("every") not in (None, "none"):
        form = {"every": w["every"], "time": w.get("time") or "09:00", "more": w.get("more") or [], "day": w.get("day") or 1, "days": [days.index(d) for d in w.get("days") or [] if d in days] or [1]}
        for form in (form, form | {"more": []}):          # 8:30 and 17:00 do not go into one plan: then the first of them, and a word about it
            try:
                schedule = cron.build(form)
                break
            except (AIError, ValueError, KeyError):
                remarks["odd"].append({"code": "schedule"})
        if said and not said.get("said") and not remarks["odd"]:          # a day, but no hour
            remarks["odd"].append({"code": "time"})
    steps, flat = [], mend.flat(text)
    known = known | {"english": mend_en.is_english(text)}
    last: str | None = None          # the step before; then the check in force; then the ends of the two ways behind it
    fork, ways, chains, rows = None, {}, [], None
    for s in mend.plain(raw.get("steps"), known, text, [str(c) for c in raw.get("cannot") or []]):
        do, sid = s["do"], f"s{len(steps) + 1}"
        way = s.get("if") if fork and s.get("if") in ("yes", "no") else "always"
        after, when = [], "ok"
        if way != "always":
            after, when = ([ways[way]], "ok") if way in ways else ([fork], "ok" if way == "yes" else "else")
        elif fork and ways:          # after both ways: whoever ran hands on
            after, when = ([ways.get("yes", fork), ways["no"]], "ok") if "no" in ways else ([ways["yes"], fork], "else")          # with one way only: behind it, or past it
            fork, ways = None, {}
        elif last:
            after = [last]
        if do == "find" and way == "always":
            if last:
                chains.append(last)
            after = []
        elif (do == "read" or do == "zip" and known["english"]) and way == "always" and last and steps[-1]["do"] == "find":          # several choices of files right before it: all of them go into the table
            both = [p["id"] for p in steps[len(steps) - next((i for i, p in enumerate(reversed(steps)) if p["do"] != "find"), len(steps)):]]
            after, chains = both, [c for c in chains if c not in both]
        elif do == "save" and s.get("rows") and rows:
            after, when = [rows], "ok"
        elif do in ("note", "mail") and way == "always" and s.get("of") is not None and s["of"] < len(chains):          # "how many invoices there were", and the quotes went elsewhere
            after = [chains[s["of"]]]
        elif do in ("note", "mail") and chains and way == "always":          # the closing word belongs to all lines of work
            after, chains = [*chains, *after], []
        given = _values(s, known, text)
        if do in flows.NEEDS_TABLE and not any(p["do"] == "read" for p in steps) and any(p["do"] == "find" for p in steps):
            steps.append({"id": sid, "do": "read", "after": after, "when": when, "set": {}, "from": ""})          # forgotten by the model: without it nothing works
            after, when, sid = [sid], "ok", f"s{len(steps) + 1}"
        quote = str(s.get("q") or "").strip()
        good = bool(mend.flat(quote)) and mend.flat(quote) in flat
        if not good:          # the model gave no quote or changed it: is there a clause that names the column, the file or the folder?
            quote = _clause(text, given) or known["english"] and (mend_en.clause_of(do, given, text) or do in _WISH and next((c.strip() for c in re.split(r"[;\n]|[.,:]\s", text) if re.search(rf"(?i){_WISH[do]}", c)), "")[:200]) or ""
            good = bool(quote)
        steps.append({"id": sid, "do": do, "after": after, "when": when, "set": given, "from": quote if good else ""})
        if not good and do != "read":
            remarks["guessed"].append(sid)
        if way != "always":
            ways[way] = sid
        if do == "check":
            fork, ways = sid, {}
        if do in ("read", "keep", "dedupe"):
            rows = sid
        if way == "always" and not (do == "save" and s.get("rows") and rows and last != rows):
            last = sid
    flow = flows.tidy({"name": raw.get("name") or text[:30], "schedule": schedule, "steps": steps, "say": text})
    pronoun = r"(?i)(?:we|it|they|i|you|the|this|that|there|all|which|who|because|since|as|so)\b"          # "we've got it on paper anyway" is no wish
    remarks["cannot"] = [c for c in (str(x).strip()[:120] for x in raw.get("cannot") or []) if mend.flat(c) and _shared(mend.flat(c), flat) >= .7 * len(mend.flat(c)) and not mend.LEAVE.search(c) and not mend.MINE.search(c) and not re.search(r"(?i)\bdo nothing\b", c)
                         and (not known["english"] or mend_en.impossible(c) or not re.match(pronoun, c) and not any(mend.flat(c) in mend.flat(s["from"]) for s in flow["steps"]))]
    for c in [*beyond, *(mend_en.impossible(text) if known["english"] else [])]:          # said even when the model has passed over it; of two pieces of the same wish the longer one
        if not any(mend.flat(c) in mend.flat(x) for x in remarks["cannot"]):
            remarks["cannot"] = [x for x in remarks["cannot"] if mend.flat(x) not in mend.flat(c)] + [c]
    remarks["cannot"] = remarks["cannot"][:5]
    remarks["open"] = [c for c in _open(text, [s["from"] for s in flow["steps"]] + remarks["cannot"], schedule, {s["do"] for s in flow["steps"]} | ({"sort"} if known["english"] and not any(s["do"] == "read" for s in flow["steps"]) else set()) | ({"sum"} if any("{sum:" in str(s["set"].get("text")) or s["set"].get("total") for s in flow["steps"]) else set()) | ({"rename"} if any(s["do"] in ("move", "copy") and s["set"]["name"] for s in flow["steps"]) else set())) if not known["english"] or mend_en.is_wish(c, flow["steps"])]
    if known["english"]:
        for c in mend_en.unsure(text, flow, known, remarks["cannot"]):
            if not any(c in x or x in c for x in remarks["open"]):
                remarks["open"] = [*remarks["open"], c][:5]
    return flow, remarks


def _values(s: dict, known: dict, text: str) -> dict:
    """The fields of the model in the form of the flow, with names set right against what is there."""
    do = s["do"]
    v = {k: x for k, x in s.items() if k in flows.SPEC[do]}
    heads = list(dict.fromkeys(h for hs in known["heads"].values() for h in hs))

    def column(name: str) -> str:
        return name if not name or name in heads else next((h for h in heads if table.same(h) == table.same(name)), name)
    if do == "find":
        v["folder"] = _folder(str(s.get("folder") or ""), known["folders"])
        names = str(s.get("names") or "*").strip()
        if "/" in names.replace("\\", "/") and not v["folder"]:          # Sales/*.csv
            v["folder"], _, names = names.replace("\\", "/").rpartition("/")
        v["names"], v["deep"] = names or "*", bool(s.get("subfolders"))
        n = s.get("age_n") if isinstance(s.get("age_n"), int) else 0
        if s.get("age") in ("older", "newer") and n > 0:
            v[s["age"]], v["unit"] = n, s.get("age_unit") or "day"
        v["bigger"] = s.get("bigger_mb") or None
    elif do in ("move", "copy"):
        v["name"] = str(s.get("new_name") or "").replace("\\", "/").rpartition("/")[2]
        if re.fullmatch(r"\{name\}(?:\.\w+|\.?\{ext\})?", v["name"]):          # its own name is no new one
            v["name"] = ""
        if known.get("english") and not mend_en.renamed(v["name"], text) and not mend.by_example(text, known["files"], known["day"]["today"]):          # another name only where somebody speaks of names
            v["name"] = ""
    elif do == "zip":
        v["remove"], v["name"] = bool(s.get("remove_originals")), re.sub(r"(?i)(\.zip)+$", ".zip", str(s.get("name") or ""))
    elif do == "sort":
        v["column"], v["down"], v["top"] = column(str(s.get("column") or "")), s.get("order") == "large_first", s.get("top") or None
    elif do == "keep":
        v["column"], v["value"] = column(str(s.get("column") or "")), str(s.get("value") if s.get("value") is not None else "")
        if v.get("op") not in ("empty", "not_empty") and (not v["value"] or re.search(r"[{}\"]", v["value"]) and (not tokens.used(v["value"]) or " " in v["value"] or len(tokens.used(v["value"])) > 1 or v.get("op") in ("<", ">", "<=", ">=") and v["value"] != "{today}")):          # punctuation instead of a value
            near = next((c for c in (str(s.get("q") or ""), *re.split(r"[、。，;；\n]|,\s|\.\s", text)) if v["column"] and v["column"] in c), "")
            found = {mend.amount(x) for x in re.findall(r"(?<![A-Za-z0-9.])\d[\d,]*(?:\.\d+)?\s*[万千億亿]?(?![\d)）.])", near)}
            v["value"] = found.pop() if len(found) == 1 else ""
        m = re.fullmatch(r"\[(.+)\]", v["value"])
        if m:
            v["value"] = f"[{column(m[1])}]"
        elif v["value"] in heads and v["value"] != v["column"] and v["op"] in (">=", "<=", ">", "<", "=", "!="):
            v["value"] = f"[{v['value']}]"
    elif do == "sum":
        v["by"], v["columns"], v["total"] = [column(c) for c in s.get("by") or []], [column(c) for c in s.get("columns") or []] if s.get("how") != "count" else [], bool(s.get("total_row"))
    elif do == "dedupe":
        v["columns"] = [column(c) for c in s.get("columns") or [] if str(c).strip() not in ("*", "all", "全部", "全て", "すべて")]
    elif do == "save":
        v["columns"] = [column(str(c)) for c in s.get("columns") or []]
        v["split"] = column(str(s.get("one_file_per") or "")) if mend.APART.search(text) or "{value}" in str(s.get("name")) else ""          # "per shop" alone means the sum
        if v.get("name") and not re.search(r"(?i)\.(csv|xlsx)$", v["name"]):
            v["name"] = re.sub(r"(?i)\.(xls|txt|xlsm)$", "", v["name"]) + ".xlsx"
        if "{value}" in str(v.get("name")) and not v["split"]:
            v["name"] = v["name"].replace("{value}", "")
    elif do == "check":
        v["column"] = column(str(s.get("column") or "")) if s.get("what") == "total" else ""
    elif do == "note":
        v["name"] = str(s.get("file") or "")
    elif do == "mail" and not v.get("name"):
        v["name"] = "mail_{today}.eml"
    if do == "rename" or do in ("move", "copy") and v["name"]:
        v["name"] = mend.by_example(text, known["files"], known["day"]["today"]) or (mend_en.new_name(text, str(v.get("name") or ""), known["files"]) if known.get("english") else mend_cjk.new_name(text) if "{" not in str(v.get("name")) else "") or str(v.get("name") or "")
    for k in ("name", "to"):
        if isinstance(v.get(k), str) and (do, k) != ("mail", "to"):
            v[k] = mend.alive(mend.spoken(v[k], text, do in ("move", "copy", "rename")), known["day"])
    if do in ("save", "zip", "note", "mail") and v.get("name"):
        kinds = {"save": "xlsx|csv", "zip": "zip", "note": "txt|md|csv", "mail": "eml|txt|md"}[do]
        stem = re.sub(rf"(?i)\.(?:{kinds})$", "", v["name"].rsplit("/", 1)[-1])
        m = re.search(rf"{re.escape(stem)}\.({kinds})(?![A-Za-z])", text) if stem and "{" not in stem else None
        fixed = re.search(rf"{re.escape(stem.split('{')[0])}(20\d{{6}}|20\d{{2}}-\d{{2}}-\d{{2}})\.({kinds})(?![A-Za-z])", text) if re.search(r"\{(?:today|yyyymmdd)\}$", stem) and stem[0] != "{" else None
        if fixed and fixed[1] not in (known["day"]["today"], known["day"]["yyyymmdd"]):          # another day than today was written: that day is meant
            v["name"] = v["name"].rpartition("/")[0] + "/" * ("/" in v["name"]) + fixed[0]
        elif fixed:          # with or without the lines between the figures, as in the request
            v["name"] = re.sub(r"\{(?:today|yyyymmdd)\}", "{today}" if "-" in fixed[1] else "{yyyymmdd}", v["name"])
        elif m:          # the ending that the person wrote
            v["name"] = re.sub(rf"(?i)(?:\.(?:{kinds}))?$", f".{m[1]}", v["name"], count=1)
        v["name"] = mend.with_folder(str(v["name"]), text, known["folders"], _folder)
    if known.get("english"):
        for k in ("to", "name"):
            if isinstance(v.get(k), str) and (do, k) != ("mail", "to") and do in ("move", "copy", "save", "zip", "note", "mail"):
                v[k] = mend_en.whole_path(v[k], text, known["folders"], k == "name" and do in ("move", "copy"))
    for k in ("to", "name"):          # {date} and the like: words that small models like to make up
        if isinstance(v.get(k), str) and (do, k) != ("mail", "to"):
            v[k] = re.sub(r"\{(?:date|日付|日期)\}", "{file_date}" if do in ("rename", "move", "copy") else "{today}", v[k]).replace("\\", "/").strip("/ ")
    return v


def _folder(name: str, have: list[str]) -> str:
    name = name.replace("\\", "/").strip("/ ")
    if name in ("", ".", "(top)", "top"):
        return ""
    if name in have:
        return name
    try:
        name = clean(name)
    except AIError:
        return name
    last = [h for h in have if h.rsplit("/", 1)[-1] == name]
    return last[0] if len(last) == 1 else next((h for h in have if table.same(h) == table.same(name)), name)


def _shared(a: str, b: str) -> int:
    return difflib.SequenceMatcher(None, a, b, autojunk=False).find_longest_match().size


_CUT = re.compile(r"[。．！!？?\n;；]+|\.(?=\s|$)")
_SMALL = re.compile(r"(?i)^(?:thanks|thank you|many thanks|cheers|ta\b|please$|hi\b|hello|good (?:morning|afternoon)|sorry|よろしく|お願い|宜しく|ありがとう|すみません|谢谢|拜托|麻烦|以上)")


_WISH = {"sum": r"\btotals?\b(?! (?:column|file|sheet))|\baverage|\badd(?:ed|ing)? (?:\w+ ){0,3}up\b|合計|集計|平均|合计|汇总|总和", "sort": r"\bsort(?:ed)?\b(?![/\"”])(?! (?:\w+ ){0,8}?(?:into|out)\b)|\bin (?!the )(?:\w+ )?order\b|alphabetical|順に並|並べ替え|並べて|排序|从[高大多]到[低小少]|从[低小少]到[高大多]", "zip": r"(?<![\w.])zip(?:ped)?(?!\w)", "rename": r"\brename|名前を変え|リネーム|改名|重命名",
         "dedupe": r"\bduplicate|\bdoubles\b|\bin (?:there )?twice\b|重複|重复", "mail": r"\bdraft (?:\w+ ){0,3}?(?:e-?mail|letter|message|to \S+@)|\be-?mail draft|メールの?下書き|邮件草稿"}


def _open(text: str, covered: list[str], schedule: str, kinds: set[str] = frozenset(("sum", "sort", "zip", "rename", "dedupe", "mail"))) -> list[str]:
    """Whole sentences of the request in which no step has its origin, and clauses with a verb that no step answers."""
    marks = [mend.flat(c) for c in covered if c]
    out = [c.strip()[:120] for do, verb in _WISH.items() if do not in kinds for c in re.split(r"[、。，;；\n]|,\s|\.\s", text) if re.search(rf"(?i){verb}", c)][:3]
    for part in _CUT.split(text):
        flat = mend.flat(part)
        if len(flat) < 8 or _SMALL.match(part.strip()) or mend.LEAVE.search(part) and not mend.TELL.search(part):
            continue
        if not any(m in flat or flat in m or _shared(m, flat) >= .6 * len(flat) for m in marks) and not (schedule and (say_when.when(part) or re.search(r"毎|平日|月末|每|工作日|\d+\s*[時时点:]", part))):
            out.append(part.strip()[:120])
    return list(dict.fromkeys(out))[:4]

