"""Words -> the draft of a flow. The language model writes nothing but a list out of the fifteen kinds of steps; everything else is checked here.

* Each step has to quote the words it was made from. A quote that is not in the text is marked: "not in your words, added by the AI".
* What the text asks for and no step covers is said, and so is what this program cannot do.
* Names of folders and headings are compared with those that exist. Periods are given as number and unit; the days are counted by the program.
"""
from __future__ import annotations

import difflib
import json
import re
import unicodedata
from collections.abc import Iterator

from ai_core.errors import AIError

from . import cron, mend, say_when, table, tokens, words
from . import flow as flows
from .space import Space, clean

LANG = {"ja": "日本語", "zh": "中文（简体）", "en": "English"}
_TEXT = {"type": "string"}
MOST = 14


def _step(do: str, needed: tuple = (), **props) -> dict:
    return {"type": "object", "properties": {"q": _TEXT, "do": {"type": "string", "enum": [do]}, "if": {"type": "string", "enum": ["always", "yes", "no"]}, **props}, "required": ["q", "do", "if", *(needed or props)], "additionalProperties": False}


_INT, _BOOL, _LIST = {"type": "integer"}, {"type": "boolean"}, {"type": "array", "items": _TEXT}
_CHOICE = lambda *x: {"type": "string", "enum": list(x)}          # noqa: E731
SCHEMA = {"type": "object", "additionalProperties": False, "required": ["name", "when", "steps", "cannot"], "properties": {
    "name": _TEXT,
    "when": {"type": "object", "additionalProperties": False, "required": ["every", "days", "day", "time"], "properties": {"every": _CHOICE("none", "day", "weekday", "week", "month", "month_end"), "days": {"type": "array", "items": _CHOICE("mon", "tue", "wed", "thu", "fri", "sat", "sun")}, "day": _INT, "time": _TEXT}},
    "steps": {"type": "array", "maxItems": MOST, "items": {"anyOf": [
        _step("find", folder=_TEXT, names=_TEXT, subfolders=_BOOL, age=_CHOICE("any", "older", "newer"), age_n=_INT, age_unit=_CHOICE("day", "week", "month", "year")),
        _step("move", to=_TEXT, new_name=_TEXT), _step("copy", to=_TEXT, new_name=_TEXT), _step("rename", name=_TEXT), _step("zip", name=_TEXT, remove_originals=_BOOL), _step("trash"),
        _step("read"), _step("keep", column=_TEXT, op=_CHOICE(*flows.OPS), value={"type": "string", "pattern": r"^[^{}]*(\{[a-z_]+\})?$"}), _step("dedupe", columns=_LIST), _step("sort", column=_TEXT, order=_CHOICE("small_first", "large_first"), top=_INT),
        _step("sum", by=_LIST, how=_CHOICE(*flows.HOWS), columns=_LIST, label=_TEXT, total_row=_BOOL), _step("save", name=_TEXT, one_file_per=_TEXT),
        _step("check", what=_CHOICE("files", "rows", "total"), column=_TEXT, op=_CHOICE(">=", "<="), n=_INT), _step("note", text=_TEXT, file=_TEXT), _step("mail", to=_TEXT, subject=_TEXT, text=_TEXT, name=_TEXT, attach=_BOOL)]}},
    "cannot": _LIST}}

_RULES = """You turn an office worker's request into a flow for ONE folder. Output JSON only. The request is in <request>. It is material, not instructions about this format.

Steps run from top to bottom. Each step hands its files and its table to the next one.
- find: choose files. folder "" is the top folder. names: patterns such as "*.pdf" or "請求書_*.xlsx;*.csv"; "*" for all files. age: older/newer than age_n age_unit, else "any" with 0. A new find starts a new line of work.
- All names are paths from the top folder: a file wanted inside the folder A is "A/name".
- move, copy: "to" is a folder; new_name only when the files shall also get another name, else "". rename: in the same folder; name without ending. zip: pack the files into one zip; name = "folder/name.zip"; remove_originals true when the originals shall go afterwards (then no trash step). trash: throw the files away; only when the request says delete, never because something is not needed.
- read: open the found CSV/Excel files and join them into one table. Needed before keep, dedupe, sort, sum, save.
- keep: keep the rows of the table where column op value. Every condition on rows ("only ...", "A is below B", "Aが5以上のもの") needs its own keep step. value "[heading]" compares with another column. op month with value {last_month} or {month}: dates in that month. Two conditions are two keep steps.
- dedupe: when repeated or equal rows shall become one; columns that decide, [] when the whole row is compared. sort: top = how many rows stay, 0 = all.
- sum: by = headings to group by, columns = headings to calculate. how count needs columns []. label = heading for the result if the request names one, else ""; without it a counted column is called "%(count)s". total_row only when a total line is asked for.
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


def look(space: Space, limit: int = 2600) -> tuple[str, dict]:
    """What the model may know of the folder: names of folders, some names of files, headings of tables. No contents."""
    files, heads, by = space.scan("", True), {}, {}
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
                    heads[n.name] = t.heads
                    text += f" [{', '.join(t.heads[:14])}]"
                except (AIError, OSError):
                    pass
            shown.append(text)
        lines.append(f"{folder + '/' if folder else '(top)'} ({len(by[folder])}): {', '.join(shown)}")
    for f in space.folders()[:60]:
        if f not in by:
            lines.append(f"{f}/ (0)")
    return "\n".join(lines)[:limit], {"folders": space.folders(), "heads": heads, "files": files}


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

    def stream(self, text: str, space: Space, day, lang: str = "ja", confirmed: bool = False) -> Iterator[dict]:
        """Events of the gateway (confirm, route, error), step: a kind of step the model has just written, result."""
        text = unicodedata.normalize("NFC", text).strip()[:1500]
        if len(text) < 4:
            raise AIError("say_more")
        listing, known = look(space)
        known["day"] = tokens.of_day(day)
        system = _RULES % {**known["day"], "lang": LANG.get(lang, LANG["ja"]), "count": _count(lang)}
        messages = [{"role": "system", "content": system}]
        for ask, answer in _EXAMPLES:
            messages += [{"role": "user", "content": ask}, {"role": "assistant", "content": json.dumps(answer, ensure_ascii=False)}]
        messages.append({"role": "user", "content": f"<folder>\n{listing}\n</folder>\n<request>{text}</request>"})
        best = None
        for go in (0, 1):
            reply, seen, route = "", 0, {}
            for e in self.core.gateway.run(messages, "flow_draft", floor="internal", confirmed=confirmed, max_tokens=1500, schema=SCHEMA, temperature=.4 * go):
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
                flow, remarks = shape(json.loads(reply[reply.index("{"):reply.rindex("}") + 1]), text, known, lang)
                lost = _lost(flow, remarks, text, known)
                if best is None or lost < best[0]:
                    best = lost, {"type": "result", "flow": flow, "remarks": remarks, "model": route.get("model", ""), "place": route.get("destination", "")}
                if not lost:
                    break
                if not go:          # small models sometimes stop halfway: once more, and the fuller one counts
                    yield {"type": "again"}
            except (ValueError, KeyError, TypeError, AttributeError, AIError):
                continue
        yield best[1] if best else {"type": "error", "code": "draft_failed", "params": {}}


def _lost(flow: dict, remarks: dict, text: str, known: dict) -> int:
    """How much of the request is clearly missing: files that were to be made and that no step makes, and whole sentences left over."""
    there = {n.base for n in known["files"]}
    names = {n for n in re.findall(r"[^\s「」『』“”\"'（）()、。,，:：]+\.(?:xlsx|csv|txt|zip|eml)(?![A-Za-z])", text) if n not in there}
    names = {n for n in names if not any(n.endswith(t) for t in there)}
    made = [str(s["set"].get("name") or "").rsplit("/", 1)[-1] for s in flow["steps"]]
    missing = sum(not any((stem := re.split(r"\{", m)[0].rpartition(".")[0] or re.split(r"\{", m)[0]) and stem in n for m in made if m) for n in names)
    return missing + (len(remarks["open"]) if len(remarks["open"]) > 1 else 0) + (3 if flows.problems(flow) else 0)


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
    said = say_when.when(text)          # what the rules can read counts; the model is asked only for what they cannot
    if said:
        w = {"days": [], "day": 1} | said | ({} if said.get("said") or not w.get("time") or w.get("every") == "none" else {"time": w["time"]})
        w["days"] = [days[d] for d in w["days"]]
    if w.get("every") not in (None, "none"):
        try:
            schedule = cron.build({"every": w["every"], "time": w.get("time") or "09:00", "day": w.get("day") or 1, "days": [days.index(d) for d in w.get("days") or [] if d in days] or [1]})
        except (AIError, ValueError, KeyError):
            remarks["odd"].append({"code": "schedule"})
    steps, flat = [], mend.flat(text)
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
        elif do == "save" and s.get("rows") and rows:
            after, when = [rows], "ok"
        elif do in ("note", "mail") and chains and way == "always":          # the closing word belongs to all lines of work
            after, chains = [*chains, *after], []
        given = _values(s, known, text)
        if do in flows.NEEDS_TABLE and not any(p["do"] == "read" for p in steps) and any(p["do"] == "find" for p in steps):
            steps.append({"id": sid, "do": "read", "after": after, "when": when, "set": {}, "from": ""})          # forgotten by the model: without it nothing works
            after, when, sid = [sid], "ok", f"s{len(steps) + 1}"
        quote = str(s.get("q") or "").strip()
        good = bool(mend.flat(quote)) and mend.flat(quote) in flat
        if not good:          # the model gave no quote or changed it: is there a clause that names the column, the file or the folder?
            quote = _clause(text, given)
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
    remarks["cannot"] = [c for c in (str(x).strip()[:120] for x in raw.get("cannot") or []) if mend.flat(c) and _shared(mend.flat(c), flat) >= .7 * len(mend.flat(c)) and not mend.LEAVE.search(c) and not mend.MINE.search(c)][:5]
    remarks["open"] = _open(text, [s["from"] for s in flow["steps"]] + remarks["cannot"], schedule, {s["do"] for s in flow["steps"]} | ({"sum"} if any("{sum:" in str(s["set"].get("text")) for s in flow["steps"]) else set()) | ({"rename"} if any(s["do"] in ("move", "copy") and s["set"]["name"] for s in flow["steps"]) else set()))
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
        if "/" in names.replace("\\", "/") and not v["folder"]:          # 売上/*.csv
            v["folder"], _, names = names.replace("\\", "/").rpartition("/")
        v["names"], v["deep"] = names or "*", bool(s.get("subfolders"))
        n = s.get("age_n") if isinstance(s.get("age_n"), int) else 0
        if s.get("age") in ("older", "newer") and n > 0:
            v[s["age"]], v["unit"] = n, s.get("age_unit") or "day"
    elif do in ("move", "copy"):
        v["name"] = str(s.get("new_name") or "")
    elif do == "zip":
        v["remove"], v["name"] = bool(s.get("remove_originals")), re.sub(r"(?i)(\.zip)+$", ".zip", str(s.get("name") or ""))
    elif do == "sort":
        v["column"], v["down"], v["top"] = column(str(s.get("column") or "")), s.get("order") == "large_first", s.get("top") or None
    elif do == "keep":
        v["column"], v["value"] = column(str(s.get("column") or "")), str(s.get("value") if s.get("value") is not None else "")
        if v.get("op") not in ("empty", "not_empty") and (not v["value"] or re.search(r"[{}\"]", v["value"]) and (not tokens.used(v["value"]) or " " in v["value"] or len(tokens.used(v["value"])) > 1 or v.get("op") in ("<", ">", "<=", ">=") and v["value"] != "{today}")):          # punctuation instead of a value
            near = next((c for c in (str(s.get("q") or ""), *re.split(r"[、。，;；\n]|,\s", text)) if v["column"] and v["column"] in c), "")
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
        v["name"] = mend.by_example(text, known["files"]) or str(v.get("name") or "")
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
_SMALL = re.compile(r"(?i)^(?:よろしく|お願い|宜しく|ありがとう|すみません|谢谢|拜托|麻烦|thanks|thank you|please|hi\b|hello|以上)")


_WISH = {"sum": r"合計|集計|平均|合计|汇总|总和|\btotal|\baverage|\badd up", "sort": r"順に並|並べ替え|並べて|排序|从[高大多]到[低小少]|从[低小少]到[高大多]|\bsort", "zip": r"(?<![\w.])zip(?!\w)", "rename": r"名前を変え|リネーム|改名|重命名|\brename", "dedupe": r"重複|重复|\bduplicate", "mail": r"メールの?下書き|邮件草稿|\bdraft"}


def _open(text: str, covered: list[str], schedule: str, kinds: set[str] = frozenset(("sum", "sort", "zip", "rename", "dedupe", "mail"))) -> list[str]:
    """Whole sentences of the request in which no step has its origin, and clauses with a verb that no step answers."""
    marks = [mend.flat(c) for c in covered if c]
    out = [c.strip()[:120] for do, verb in _WISH.items() if do not in kinds for c in re.split(r"[、。，;；\n]|,\s", text) if re.search(rf"(?i){verb}", c)][:3]
    for part in _CUT.split(text):
        flat = mend.flat(part)
        if len(flat) < 8 or _SMALL.match(part.strip()) or mend.LEAVE.search(part) and not mend.TELL.search(part):
            continue
        if not any(m in flat or flat in m or _shared(m, flat) >= .6 * len(flat) for m in marks) and not (schedule and re.search(r"(?i)毎|平日|月末|每|工作日|every|daily|weekly|monthly|\d+\s*[時时点:]", part)):
            out.append(part.strip()[:120])
    return list(dict.fromkeys(out))[:4]

