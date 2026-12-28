"""What can be read off an English request by rules: which files, which rows, which columns, and what this program cannot do.

``mend`` compares the draft of the model with it. Where these rules find nothing, the draft stays as it is.
"""
from __future__ import annotations

import datetime as dt
import re

from ai_core import dates
from ai_core.words_en import MONTH, month

from . import engine, say_when, table, tokens

QUOTE = r"[“”\"‘’']"
_D = r"\d[\d,]*(?:\.\d+)?(?:\s?k\b)?"
_N = rf"(?:£\s?)?{_D}"
_SMALL = {w: n for n, w in enumerate("one two three four five six seven eight nine ten eleven twelve".split(), 1)} | {"a": 1, "an": 1, "half a": 0, "fifteen": 15, "twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "ninety": 90, "a hundred": 100, "half a dozen": 6, "a dozen": 12, "a couple of": 2}
_WORD = "|".join(sorted(_SMALL, key=len, reverse=True))
_BARE = r"(?:the |any |all |every |those |ones? |files? |things? )*"
C = r"(?:[^.;,\n]|\.(?=\w)|,(?=\d))*"          # the rest of a clause: the point in "list.xlsx" and the comma in "1,000" do not end it


def is_english(text: str) -> bool:
    return len(re.findall(r"[\u3040-\u30ff\u4e00-\u9fff]", text)) <= len(re.findall(r"[A-Za-z]{2,}", text))


def is_number(text: str) -> bool:
    return bool(re.fullmatch(rf"(?i)\s*(?:{_N}|{_WORD})\s*", text))


def number(text: str) -> str:
    """£1,200 -> 1200, 1.5k -> 1500, three -> 3"""
    text = text.replace(",", "").replace("£", "").strip().lower()
    if text in _SMALL:
        return str(_SMALL[text])
    n = float(text.removesuffix("k").strip()) * (1000 if text.endswith("k") else 1)
    return str(int(n)) if n == int(n) else str(n)


# ---------------------------------------------------------------- which files
_UNIT = r"(days?|weeks?|fortnights?|months?|years?)(?!\s+(?:of|off|left|holiday|leave|overtime|late|taken)\b)"
_OLD = re.compile(rf"(?i)\b(?:older than|over|more than|at least|beyond|upwards of|(?:untouched|unchanged|unopened|not (?:been )?(?:touched|changed|opened|updated|used|edited)|(?:has|have)n['’]?t (?:been )?(?:touched|changed|opened|updated|used|edited)|nobody has (?:touched|opened|changed)|no one has (?:touched|opened|changed))[^.;,\n]{{0,20}}?\b(?:for|in)(?: over| more than| at least| the last| the past)?)\s+(\d+|{_WORD})\s+{_UNIT}\b|\b(\d+|{_WORD})\s+{_UNIT}\s+(?:old|ago)\s+(?:or more|or older|and over|plus)\b|\b(\d+|{_WORD})\s+{_UNIT}\s+or (?:older\b|more\b(?=\s+old))|\b(\d+)\s?\+\s*{_UNIT}")
_NEW = re.compile(rf"(?i)\b(?:newer than|less than|under|younger than|not older than|no older than)\s+(\d+|{_WORD})\s+{_UNIT}\b|\b(?:in|within|from|during|over|of)\s+(?:the\s+)?(?:last|past)\s+(?:(\d+|{_WORD})\s+)?{_UNIT}\b|\b(?:the\s+)?(?:last|past)\s+(\d+|{_WORD})\s+{_UNIT}\b")


AGED = re.compile(r"(?i)\b(?:old|older|oldest|newer|recent|last|past|since|ago|untouched|unchanged|changed|touched|before|after|earlier|this (?:week|month|year))\b")


def age_in(text: str) -> tuple[str, int, str] | None:
    """older than 90 days, not touched for a year / changed in the last week"""
    for kind, pattern in (("older", _OLD), ("newer", _NEW)):
        for m in pattern.finditer(text):
            if re.match(r"['’]?\s+(?:of\s+)?(?:annual\s+)?(?:holiday|leave|left|notice|overtime|allowance)\b", text[m.end():]):          # "more than 10 days' holiday left"
                continue
            g = [x for x in m.groups() if x]
            unit, n = g[-1].lower().rstrip("s"), int(number(g[0])) if len(g) > 1 else 1
            if unit == "fortnight":
                unit, n = "week", 2 * n
            if not n:          # half a year
                unit, n = {"year": ("month", 6), "month": ("week", 2)}.get(unit, ("day", 1))
            if len(g) == 1 and unit in ("month", "year") and not re.match(r"(?i)in|within|during|over", m[0]):          # "sales of last month" is no age of a file
                continue
            return kind, n, unit
    return None


_MB = r"(\d+(?:\.\d+)?)\s*(mb|meg(?:abyte)?s?|gb|gigs?|gigabytes?)\b"
_BIG = re.compile(rf"(?i)\b(?:over|larger than|bigger than|more than|above|exceed(?:s|ing)?|greater than|heavier than|at least)\s+{_MB}|{_MB}\s+(?:or (?:more|bigger|larger|over)|and (?:up|over)|plus)")


def size_in(text: str) -> int:
    """larger than 10 MB -> 10"""
    m = _BIG.search(text)
    if not m:
        return 0
    n, unit = m[1] or m[3], (m[2] or m[4]).lower()
    return max(1, int(float(n) * (1024 if unit[0] == "g" else 1)))


KINDS = (("pdf", r"pdf"), ("xlsx", r"excel(?: files?| tables?| sheets?)?|xlsx?|spreadsheet|workbook"), ("csv", r"csv"), ("docx", r"word (?:doc|file)(?:ument)?|docx?"), ("txt", r"text file|txt"), ("bmp", r"bmp|bitmap"), ("jpg", r"jpe?g"), ("zip", r"zips|zip files?"), *((e, e) for e in ("png", "gif", "tif", "log", "tmp", "bak", "mp4", "mov", "eml", "pptx")))
_ANY = rf"(?:{QUOTE}([^“”\"\n]{{2,40}}?){QUOTE}|([\w&-]{{3,}}))"
_STARTS = re.compile(rf"(?i)\b(?:start(?:s|ing)?|begin(?:s|ning)?) with (?:the (?:word|letters?) )?{_ANY}")
_HOLDS = re.compile(rf"(?i)\b(?:with|have|has|having|contain(?:s|ing)?|includ(?:es|ing)|say(?:s|ing)?) (?:the (?:words?|name) )?{_ANY}(?: \w+)? (?:in|on|as part of) (?:the |its |their )?(?:file ?)?(?:names?|titles?)\b|\bnames? (?:that )?(?:contain(?:s|ing)?|includ(?:es|ing)|ha(?:s|ve|ving)|with|mention(?:s|ing)?|say(?:s|ing)?) (?:the (?:words?|name) )?{_ANY}|\b(?:marked|labelled|tagged) (?:as )?{_ANY}")
_BUT = re.compile(rf"(?i)\b(?:except(?: for)?|apart from|but not|(?:(?<=\beverything )|(?<=\ball )|(?<=\banything )|(?<=\bthe lot ))but|excluding|other than|leav(?:e|ing) out|ignor(?:e|ing)|skip(?:ping)?|without|not|never) {_BARE}({C[:-1]}{{3,60}})")
_NOT_IN = re.compile(rf"(?i)\b(?:that |which )?(?:do(?:es)?n['’]?t|do(?:es)? not|aren['’]?t|are not|isn['’]?t|is not) (?:have |contain |include |say |mention |marked |called )?(?:the (?:word|name) |an? )?{_ANY}(?: in (?:the |its |their )?(?:file ?)?names?)?")
_STAY = re.compile(rf"(?i)\b(?:leave|leaving|keep|don['’]?t (?:touch|move|delete|remove)|do not (?:touch|move|delete|remove)) {_BARE}({C[:-1]}{{3,60}}?)(?: (?:alone|as (?:it|they)|where|in place|untouched|out|please|and)\b|(?=[.;,\n])|$)|(?:^|[.;,\n]) *{_BARE}([^.;,\n]{{3,40}}?) (?:should |can |must |to )?(?:stays?|remains?)\b")


def _exists(pattern: str, files: list) -> bool:
    return not files or any(engine.fits(n.base, [pattern]) for n in files)


def kinds_in(quote: str) -> list[str]:
    """PDFs, spreadsheets, text files -> pdf, xlsx, txt; not what they are to become."""
    quote = re.sub(r"(?i)\b(?:in)?to (?:an? |one |a single )?(?:\w+ )?zip(?: file)?\b|\S+\.(?:xlsx|csv|zip|txt|pdf|eml)\b|\bzip (?:up|them|it|the|all|every)\b", "", quote)
    return [e for e, p in KINDS if re.search(rf"(?i)(?<![A-Za-z0-9*])\.?(?:{p})s?(?![A-Za-z0-9])", quote)]


def names_in(quote: str, files: list) -> str:
    """"the PDFs with 'final' in the name" -> *final*.pdf"""
    kept = _BUT.sub("", _NOT_IN.sub("", quote))
    ends = kinds_in(kept)
    found = [(m, "{}*") for m in _STARTS.finditer(kept)] + [(m, "*{}*") for m in _HOLDS.finditer(kept)]
    stems = [stem for m, form in found[:3] for word in [next(g for g in m.groups() if g)] if _exists(stem := form.format(word), files)]
    return ";".join(f"{stem}.{e}" for stem in stems or ["*"] for e in ends) or ";".join(stems)


def left_out(text: str, files: list, acts: bool = False) -> list[str]:
    """"everything except the drafts" -> !*draft*. Only what takes away files that are there. ``acts``: the files are moved or thrown away, so
    "leave the drafts alone" names some that are not meant; when they are copied or read it says nothing about the choice."""
    out = []
    for m in [*_BUT.finditer(text), *_NOT_IN.finditer(text), *(_STAY.finditer(text) if acts else ())]:
        said = next(g for g in m.groups() if g)
        ends, inside = kinds_in(said), _HOLDS.search(said) or _STARTS.search(said)
        word = next((g for g in inside.groups() if g), "") if inside else ""
        if not word and not ends:
            quoted = re.search(rf"{QUOTE}([^“”\"\n]{{2,40}}?){QUOTE}", said)
            word = quoted[1] if quoted else re.split(r"(?i)\s+(?:and|or|to|into|in|from|please|then|which|that|should|is|are|one|ones|files?|versions?|folder|where|as|alone|out)\b", said.strip())[0]
        word = re.split(r"[()]", word)[0].strip(" '\"“”‘’")
        for p in [f"*.{e}" for e in ends] if ends and not word else [word] if re.search(r"\.\w{3,4}$", word) else [f"*{w}*" for w in dict.fromkeys((word, word.removesuffix("s"), word.removesuffix("es"))) if len(w) > 2]:
            if any(engine.fits(n.base, [p]) for n in files) and not all(engine.fits(n.base, [p]) for n in files):
                out.append(f"!{p}")
                break
    return list(dict.fromkeys(out))


def chosen(find: dict, files: list) -> list:
    """The files that a choice of the draft would take today, whatever their age."""
    folder, wanted = str(find.get("folder") or ""), engine.patterns(re.sub(r"\{[a-z_]+\}", "*", str(find.get("names") or "*")), {})
    return [n for n in files if (n.folder == folder or find.get("subfolders") and (not folder or n.folder.startswith(folder + "/"))) and engine.fits(n.base, wanted)]


def _word_of(pattern: str) -> str:
    """Invoice*.pdf -> invoice"""
    return re.sub(r"[^a-z ]+", " ", re.sub(r"\.\w+$", "", pattern).casefold()).strip()


def apart(steps: list[dict], text: str, known: dict) -> list[dict]:
    """"invoices to Finance/Invoices, quotes to Finance/Quotes": the model chooses both at once and moves all of them twice. Each goes its own way."""
    in_text = lambda f: str(f.get("q") or "") in text or any(re.search(rf"(?i)(?<!\bper )(?<!\beach )(?<!\bevery )\b{re.escape(w)}", text) for w in re.findall(r"[A-Za-z]{4,}", f"{f.get('names')} {f.get('folder')}") if w.casefold() not in ("xlsx", "file"))          # noqa: E731
    finds = [s for s in steps if s["do"] == "find"]
    if len(finds) > 1 and any(map(in_text, finds)):          # tables that the person has not spoken of
        steps = [s for s in steps if s["do"] != "find" or in_text(s)]
    for i, s in enumerate(steps):          # an invoice as a PDF cannot be read together with the stock list
        both = steps[i - next((k for k, o in enumerate(reversed(steps[:i])) if o["do"] != "find"), i):i] if s["do"] == "read" else []
        if any(only_tables(f, known) for f in both):
            steps = [o for o in steps if o not in both or only_tables(o, known)]
            break
    steps = [s for i, s in enumerate(steps) if not (s["do"] in ("move", "copy") and str(s.get("to") or "").strip("/") and str(s.get("to")).strip("/") == next((f.get("folder") for f in reversed(steps[:i]) if f["do"] == "find"), None) and not s.get("new_name"))]          # "the files stay in Sales"
    for i in range(len(steps) - 3):          # two choices and then two moves: each move belongs to its own choice
        kinds = [s["do"] in ("move", "copy", "zip", "trash") for s in steps[i:i + 4]]
        if [s["do"] for s in steps[i:i + 2]] == ["find", "find"] and kinds == [False, False, True, True] and (i + 4 == len(steps) or steps[i + 4]["do"] not in ("move", "copy", "zip", "trash")):
            steps[i:i + 4] = [steps[i], steps[i + 2], steps[i + 1], steps[i + 3]]
    out: list[dict] = []
    for i, s in enumerate(steps):
        if s["do"] in ("copy", "move", "rename") and out and out[-1]["do"] in ("copy", "move", "rename") and (s.get("new_name") or s.get("name")) and (s.get("new_name") or s.get("name")) == (out[-1].get("new_name") or out[-1].get("name")):          # said once as an order and once as an example
            continue
        if s["do"] == "find" and out and out[-1]["do"] == "find" and all(s.get(k) == out[-1].get(k) for k in ("folder", "subfolders", "age", "age_n")) and s.get("if") == out[-1].get("if") and next((o["do"] for o in steps[i + 1:] if o["do"] != "find"), "") == "read":          # one choice for each of three tables that are to be joined
            out[-1]["names"] = ";".join(dict.fromkeys([*str(out[-1].get("names") or "*").split(";"), *str(s.get("names") or "*").split(";")]))
            continue
        out.append(s)
    for f in [s for s in out if s["do"] == "find"]:
        i = out.index(f)
        acts = out[i + 1:next((j for j in range(i + 1, len(out)) if out[j]["do"] not in ("move", "copy", "zip", "trash")), len(out))]
        if len(acts) < 2 or not known["files"]:
            continue
        here = chosen(f, known["files"])
        mine = []
        for a in acts:          # which of the chosen files do the words of this step name?
            quote = re.sub(r"(?i)\b(?:to|into|in|as|called)\b[^,;]*$", "", str(a.get("q") or ""))
            words = [w for w in re.findall(r"[A-Za-z]{4,}", quote.casefold())]
            hits = [w for w in dict.fromkeys(x.removesuffix("s") for x in words) if 0 < sum(w in n.stem.casefold() for n in here) < len(here)]
            mine.append(hits[0] if hits else "")
        if len(set(mine)) == len(mine) and all(mine):
            for a, word in zip(acts, mine):
                own = [p for p in str(f.get("names") or "*").split(";") if word in _word_of(p)]
                ends = {n.suffix for n in here if word in n.stem.casefold()}
                names = ";".join(own) or f"*{word}*" + (ends.pop() if len(ends) == 1 else "")
                if a is acts[0]:
                    f["names"] = names
                else:
                    out.insert(out.index(a), {**f, "q": str(a.get("q") or ""), "names": names})
    finds = [s for s in out if s["do"] == "find"]
    for s in out:          # "tell me how many invoices there were"
        asked = re.search(r"(?i)\bhow many (\w+)", str(s.get("q") or "")) if s["do"] == "note" and len(finds) > 1 else None
        if asked:
            of = [k for k, f in enumerate(finds) if asked[1].casefold().removesuffix("s") in f"{f.get('names')} {f.get('folder')}".casefold()]
            if len(of) == 1:
                s["of"] = of[0]
    return out


_SUMS = re.compile(r"(?i)\btotals?\b|\bsum|\badd|\btot\b|\btott|\baverage|\bmean\b|\bcount|how many|how much|\bnumber of|\bper\b|\bcomes? to\b|\baltogether\b|\bin all\b|\boverall|\bcombined\b|\bspen[dt]|\bow(?:e|es|ed|ing)\b")
_ASKS = re.compile(r"(?i)\b(?:if|whether|when|unless|otherwise|should|in case|provided|as long as)\b|\?")


def plain(steps: list[dict], text: str) -> list[dict]:
    """Without the steps that come from the examples of the prompt and not from the person: notices, sums and questions that nobody asked for."""
    for s in (x for x in steps if isinstance(x.get("value"), (int, float))):          # 15 -> "15"
        s["value"] = f"{s['value']:f}".rstrip("0").rstrip(".") if s["value"] else "0"
    told = re.search(r"(?i)\b(?:tell|(?:show|leave|give|get) me|let (?:me|us) know|remind(?:er)?|notify|note|notice|message|say(?:ing)?|report back|how many|how much|what|which|who|inform|flag|warn|shout|give me|alert|text file|\.txt)\b", text)
    for s in (x for x in steps if x["do"] == "note" and x.get("file")):          # a text file is only made when somebody speaks of one
        if not re.search(r"(?i)\btext file|\.(?:txt|eml)\b|\bnote (?:called|named)|\bfile (?:called|named)", text) and not re.search(r"(?i)\.eml$", str(s["file"])):
            s["file"] = ""
    steps = [s for s in steps if s["do"] != "note" or s.get("file") or not s.get("q") or told and (str(s["q"]) in text or s.get("if") in ("yes", "no"))]
    if not _SUMS.search(_PART.sub("", text)) and not re.search(r"(?i)\b(?:highest|lowest|largest|smallest|biggest|best|worst)\b[^.;\n]*\b(?:each|every|by)\b", text):          # "one file per customer" adds nothing up, and "the ten largest sales" neither
        steps = [s for s in steps if s["do"] != "sum" or any(re.search(rf"(?i)(?<!sort )(?<!sorted )(?<!order )(?<!ordered )(?<!split )\bby (?:\w+ )?(?:and )?{re.escape(str(b))}\b", text) for b in s.get("by") or [])]          # "sales by customer and branch"
    for s in (x for x in steps if x["do"] == "note" and re.search(r"(?i)\b(?:send|forward|e-?mail)\b(?! (?:me|us)\b)", str(x.get("q") or "")) and str(x["q"]) in text):          # it cannot send, but it can write what somebody will send
        s |= {"do": "mail", "to": "", "subject": "", "name": s.get("file") or "", "attach": False}
    if not _ASKS.search(text) and not re.search(r"(?i)\b\d+ (?:\w+ )?or (?:more|fewer|less)\b|\b(?:under|at least|fewer than|more than|less than) \d", text):
        steps = [s | {"if": "always"} for s in steps if s["do"] != "check"]
    names = [n.rsplit("/", 1)[-1].casefold() for _, n in file_names(text, set())]
    saves = [s for s in steps if s["do"] == "save" and not s.get("one_file_per")]
    lost = [s for s in saves if str(s.get("q") or "") not in text and str(s.get("name") or "").rsplit("/", 1)[-1].casefold() not in names]
    if any(re.search(r"\.(?:xlsx|csv)$", n) for n in names):          # a table with a name of its own making, although the request gives one
        steps = [s for s in steps if s not in lost]
    elif any(s["do"] in ("mail", "note") for s in steps) and not any(s.get("one_file_per") for s in steps) and not re.search(r"(?i)\b(?:sav(?:e|ed|ing)|files?|csvs?|excel|xlsx|spreadsheets?|tables?|workbook|sheet)\b", text):          # a letter was asked for, and no table
        steps = [s for s in steps if s not in saves or str(s.get("name") or "\0").rsplit("/", 1)[-1].casefold() in text.casefold()]
    wishes = impossible(text)
    steps = [s for s in steps if not (s["do"] == "note" and s.get("q") and str(s["q"]) in text and any(str(s["q"]) in w for w in wishes) and not re.search(r"(?i)\b(?:send|forward|e-?mail)", str(s["q"])))]          # WhatsApp: said to be impossible, and no letter instead
    if not any(s["do"] == "read" for s in steps) and any(re.search(r"\{(?:sum:|table)", str(s.get("text"))) for s in steps):          # a total in a notice, and nobody reads the table
        at = next((i for i, s in enumerate(steps) if s["do"] in ("check", "note", "mail")), len(steps))
        steps = [*steps[:at], {"q": "", "do": "read", "if": "always"}, *steps[at:]]
    first = next((i for i, s in enumerate(steps) if s["do"] in ("read", "keep", "dedupe", "sort", "sum", "save")), None)
    if first is not None and sum(s["do"] == "find" for s in steps[first:]) == 0:          # read once, and before anything is done with the table
        reads = [s for s in steps if s["do"] == "read"]
        rest = [s for s in steps if s["do"] != "read"]
        steps = [*rest[:first], *reads[:1], *rest[first:]] if reads else steps
    return steps


def _plain(text: str) -> str:
    return " ".join(re.findall(r"[a-z]+", text.casefold()))


def _both_kinds(find: dict, text: str, known: dict) -> None:
    """Sales_*_202611.csv, and the third branch sends an Excel file: unless somebody speaks of CSV, both are meant."""
    parts = [p.strip() for p in str(find.get("names") or "").split(";")]
    if re.search(r"(?i)\bcsvs?\b|\bexcel|\bxlsx\b", re.sub(r"(?i)\b(?:as|to|into) (?:an? |one )?(?:new )?(?:csv|excel|xlsx)\b", " ", without_names(text, known))):          # "save it as a CSV" speaks of the new file
        return
    for p in [p for p in parts if "*" in p and re.search(r"(?i)\w.*\.(?:csv|xlsx)$", p) and p[:1] != "!"]:
        other = re.sub(r"(?i)\.(csv|xlsx)$", lambda m: ".xlsx" if m[1].lower() == "csv" else ".csv", p)
        if other not in parts and chosen(find | {"names": other}, known["files"]):
            parts.append(other)
    find["names"] = ";".join(parts) or "*"


def sure(steps: list[dict], text: str, known: dict) -> list[dict]:
    """Small corrections that need nothing but the request: the zip as it is named, no steps for what cannot be done, no attachment that nobody wants."""
    wishes, zips = impossible(text), [n for _, n in file_names(text, set()) if n.lower().endswith(".zip") and not re.search(r"(?i)[({]|\bdate\b|\bmonth\b|\byear\b", n)]
    for s in [s for s in steps if s["do"] == "find" and sum(o["do"] == "find" for o in steps) > 1]:          # the stock list is only opened for the wish that cannot be fulfilled
        words = [w for n in chosen(s, known["files"]) for w in [_plain(n.stem)] if len(w) > 4]
        rest = _plain(re.sub("|".join(map(re.escape, wishes)) or "\0", " ", text))
        if words and wishes and all(any(w in _plain(x) for x in wishes) and w not in rest for w in words):
            steps = [o for o in steps if o is not s]
    steps = [s for s in steps if not (s["do"] in ("read", "keep", "sum", "sort", "save", "dedupe", "move", "copy") and len(str(s.get("q") or "")) > 12 and any(str(s["q"]) in w for w in wishes))]
    for s in steps:
        if s["do"] in ("move", "copy") and not s.get("new_name") and s.get("to") and re.search(rf"(?i){re.escape(str(s['to']).strip('/'))}\.zip\b", text):          # "can go into Old contracts.zip"
            s |= {"do": "zip", "name": f"{str(s['to']).strip('/')}.zip", "remove_originals": s["do"] == "move"} if not any(o["do"] == "zip" for o in steps) else {}
        if s["do"] == "mail" and s.get("attach"):
            s["attach"] = bool(re.search(r"(?i)\battach|\benclos|\binclude the (?:\w+ ){0,2}(?:file|table|list|sheet)|\bwith the (?:\w+ ){0,2}(?:file|table|sheet|spreadsheet|zip) (?:in|on|as)\b|\balong with\b", text))
    steps = [s for s in steps if s["do"] not in ("move", "copy") or str(s.get("to") or "").strip("/ ") or s.get("new_name")]          # "it stays in HR"
    steps = [s for s in steps if not (s["do"] in ("move", "copy") and s.get("new_name") and re.search(rf"(?i){re.escape(re.split(r'[.{]', str(s['new_name']).rsplit('/', 1)[-1])[0].strip() or chr(0))}\.zip\b", text) and any(o["do"] == "zip" for o in steps))]          # the zip has that name, not the files
    asked = [n for _, n in file_names(text, {n.base for n in known["files"]}) if re.search(r"(?i)\.(?:xlsx|csv)$", n) and n.rsplit("/", 1)[-1] not in {x.base for x in known["files"]}]
    saves = [s for s in steps if s["do"] == "save" and not s.get("one_file_per")]
    if len(asked) == len(saves) == 1 and not re.search(r"[({]|(?i:\bdate\b|\bmonth\b)", asked[0]) and (own := re.sub(r"(?i)\.(?:xlsx|csv)$", "", str(saves[0].get("name") or "").rsplit("/", 1)[-1])) and own.casefold() not in text.casefold() and "{" not in own:          # one new table, and the model gave it a name of its own
        saves[0]["name"] = asked[0]
    mine = [s for s in steps if s["do"] == "zip"]
    if len(mine) == len(zips) == 1 and str(mine[0].get("name") or "").rsplit("/", 1)[-1].casefold() != zips[0].rsplit("/", 1)[-1].casefold():
        mine[0]["name"] = zips[0] if "/" in zips[0] else f"{str(mine[0].get('name') or '').rpartition('/')[0]}/{zips[0]}".strip("/")
    if not re.search(r"(?i)\b(?:mov|cop(?:y|ies)|put|back|fil(?:e|ing) |go(?:es)?\b|goes|into|archiv|tid|sort|shift|drop|stick|pop|chuck|clean|clear|transfer|duplicat|bring|take|send|collect|gather|store|keep)", without_names(text, known)) and any(s["do"] == "save" or n.lower().endswith((".xlsx", ".csv")) for s in steps for _, n in file_names(text, set()) or [(0, "")]):          # "overtime of the IT people, as HR/IT overtime.xlsx": nothing is to be moved
        steps = [s for s in steps if s["do"] not in ("move", "copy")]
    if sum(s["do"] == "find" for s in steps) > 1:          # "everything else stays where it is" chooses nothing
        steps = [s for s in steps if not (s["do"] == "find" and re.search(r"(?i)\b(?:stays?|remains?|alone|untouched)\b|\beverything else\b|\bthe rest\b", str(s.get("q") or "")) and not re.search(r"(?i)\b(?:mov|cop|put|go(?:es)? to|zip|delet)", str(s.get("q") or "")))]
    for s in [s for s in steps if s["do"] == "trash"]:          # "throw out anything under £100" speaks of rows: the files that were read are not thrown away
        quote = str(s.get("q") or "")
        if any(o["do"] in ("read", "keep", "save") for o in steps[:steps.index(s)]) and (re.search(rf"(?i)£|{_THAN}\s+{_N}(?!\s*(?:days?|weeks?|months?|years?|mb))|\b(?:rows?|lines?|entries|columns?|duplicates?)\b", quote) or not re.search(r"(?i)\b(?:files?|originals?|sources?|csvs?|excels?|spreadsheets?|sheets?|folder|pdfs?|scans?|reports?|zip|them|those|these)\b", quote)):
            steps = [o for o in steps if o is not s]
    steps = [s for s in steps if not (s["do"] == "note" and (when := str(s.get("q") or "")) and say_when.when(when) and not re.search(r"(?i)\b(?:tell|remind|note|notice|message|say|warn|let|write|show|how)", when) and not any(w.casefold() in str(s.get("text") or "").casefold() for _, w in quoted(text)))]          # "Report generated at 9:00": those were the words for the time
    renames = [s for s in steps if s["do"] == "rename"]
    if len(renames) > 1 and len(re.findall(r"(?i)\brenam|\bcall\b|\bnames?\b", text)) < 3:          # one new name, told in three steps
        steps = [s for s in steps if s not in renames[1:]]
    out: list[dict] = []
    for s in steps:          # the same parts written twice
        twin = next((o for o in out if o["do"] == s["do"] == "save" and str(o.get("name")).casefold() == str(s.get("name")).casefold() and o.get("one_file_per") == s.get("one_file_per") and o.get("if") == s.get("if")), None)
        if not twin and not (s["do"] == "dedupe" and any(o["do"] == "dedupe" for o in out)):
            out.append(s)
    return out


def places(steps: list[dict], known: dict) -> list[dict]:
    """Several folders, one order: "remove the old ones from Daily reports and Scans", "back up Finance and HR". And "delete copies there that are
    older than 30 days": the old copies go, never the files that were just copied."""
    out: list[dict] = []
    for s in steps:
        spots = {}
        for part in [p.strip() for p in re.split(r"\s*;\s*", str(s.get("names") or "*").replace("\\", "/")) if p.strip()] if s["do"] == "find" else []:
            folder, _, name = part.rpartition("/")
            spots.setdefault(folder, []).append(name)
        named = [f for f in re.split(r"\s*(?:;|,| and )\s*", str(s.get("folder") or "")) if f in known["folders"]] if s["do"] == "find" and str(s.get("folder") or "") not in known["folders"] else []
        if len(spots) > 1 and all(f in known["folders"] for f in spots) and not s.get("folder"):
            out += [s | {"folder": f, "names": ";".join(n)} for f, n in spots.items()]
        elif len(named) > 1:
            out += [s | {"folder": f} for f in named]
        else:
            out.append(s)
    finds, acts = [s for s in out if s["do"] == "find"], [s for s in out if s["do"] in ("move", "copy", "trash", "zip")]
    if len(finds) > 1 and len(acts) == 1 and len({str(f.get("folder") or "") for f in finds}) == len(finds) and len(out) == len(finds) + 1 + sum(s["do"] in ("note", "mail") for s in out) and all(str(f.get("folder") or "") != str(acts[0].get("to") or "\0") for f in finds):
        rest = [s for s in out if s["do"] in ("note", "mail")]
        out = [*finds, acts[0], *rest] if acts[0]["do"] == "zip" else [*(x for f in finds for x in (f, dict(acts[0]))), *rest]
    for s in [s for s in out if s["do"] == "trash"]:
        before = out[:out.index(s)]
        copy = next((o for o in reversed(before) if o["do"] in ("copy", "zip")), None)
        if copy and copy["do"] == "copy" and copy.get("to") and not any(o["do"] == "find" for o in before[before.index(copy):]) and re.search(r"(?i)\b(?:cop(?:y|ies)|back-?ups?|there|in there)\b", str(s.get("q") or "")) and not re.search(r"(?i)\boriginals?\b", str(s.get("q") or "")):
            first = next((i for i, o in enumerate(out) if o["do"] == "find"), 0)
            out.remove(s)
            out[first:first] = [{"q": s["q"], "do": "find", "if": "always", "folder": str(copy["to"]).strip("/"), "names": "*", "subfolders": False, "age": "any", "age_n": 0, "fixed": True}, s]          # first, so that what is copied today stays
    return out


def _this_month(find: dict, quote: str, known: dict) -> None:
    """last month's reports: the month stands in their names, and it moves on with the calendar"""
    m = re.search(r"(?i)(?<!before )(?<!than )\b(?P<which>last|this) month(?:['’]s)?\b", quote)
    if not m or "day" not in known or re.search(r"(?i)\b(?:changed|modified|touched)\b", quote):
        return
    here = chosen(find, known["files"])
    for token in ("last_month", "last_yyyymm") if m["which"].lower() == "last" else ("month", "yyyymm"):
        month_ = str(known["day"].get(token) or "\0")
        hits = [n for n in here if month_ in n.stem]
        if hits:
            names = str(find.get("names") or "*")
            forms = dict.fromkeys(re.sub(rf"{re.escape(month_)}.*", f"{{{token}}}" + "*" * (not n.stem.endswith(month_)), n.stem) + n.suffix for n in hits)
            find["names"] = names.replace(month_, f"{{{token}}}") if month_ in names else ";".join(forms) if len(hits) < len(here) and len(forms) < 6 else names if len(hits) == len(here) else f"*{{{token}}}*"
            find["age"], find["age_n"] = "any", 0
            return


def source_table(text: str, known: dict, folder: str = "") -> str:
    """"List the invoices due in October in Finance/Due October.xlsx", and the model opens the table that is still to be made: the one whose name
    and headings the request speaks of, at best in the folder that the model had in mind. Nothing if two fit equally well."""
    said, bare = f" {_plain(without_names(text, known))} ", without_names(text, known)
    score = {}
    for name, heads in known["heads"].items():
        words = [w for w in _plain(name.rpartition(".")[0]).split() if len(w) > 3]
        score[name] = 2 * sum(f" {w}" in said for w in dict.fromkeys(words)) + sum(bool(re.search(rf"(?i){_heads([h])}", bare)) for h in heads if len(h) > 2)
    best = sorted(score, key=score.get, reverse=True)
    if not best or not score[best[0]]:
        return ""
    alike = [n for n in best if score[n] == score[best[0]]]
    alike = [n for n in alike if n.rpartition("/")[0] == folder] or alike
    return alike[0] if len(alike) == 1 else ""


def narrowed(find: dict, known: dict) -> None:
    """the lease (the final version): a word that only some of the chosen files bear in their names"""
    quote = _STAY.sub("", _BUT.sub("", _NOT_IN.sub("", str(find.get("q") or ""))))
    here = chosen(find, known["files"])
    places = {w.removesuffix("s") for f in known["folders"] for w in _plain(f).split()}
    words = dict.fromkeys(w.removesuffix("s") for w in re.findall(r"[a-z]{4,}", quote.casefold()) if w.removesuffix("s") not in places and w not in ("file", "files", "folder", "with", "from", "that", "this", "version", "name", "names", "table", "tables"))
    some = [w for w in words if 0 < sum(w in n.stem.casefold() for n in here) < len(here)]
    fitting = [n for n in here if all(w in n.stem.casefold() for w in some)] if some else []
    if fitting:
        tight = ";".join(re.sub(r"\*(?!.*\*)", f"*{some[-1]}*", p, count=1) for p in str(find.get("names") or "*").split(";")) if len(some) == 1 else ""          # Lease*.pdf -> Lease*final*.pdf
        find["names"] = tight if tight and chosen(find | {"names": tight}, known["files"]) == fitting else ";".join(n.base for n in fitting)


def forgotten(steps: list[dict], text: str, known: dict) -> list[dict]:
    """"put a copy of the stock list into Daily reports", and no step chooses a file: the one whose name stands there, or the folder that is named."""
    first = next((i for i, s in enumerate(steps) if s["do"] in ("move", "copy", "rename", "zip", "trash", "read", "check") or s["do"] in ("note", "mail") and re.search(r"\{(?:count|list|table|sum:)", str(s.get("text") or ""))), None)
    if first is None or any(s["do"] == "find" for s in steps) or not known["files"]:
        return steps
    for quote in (str(steps[first].get("q") or ""), text):
        said = f" {_plain(quote)} "
        core = lambda n: [w for w in _plain(re.sub(rf"\b{MONTH}", "", n.stem)).split() if len(w) > 1]          # noqa: E731 - without the month
        named = [n for n in known["files"] if len("".join(core(n))) > 3 and all(f" {w} " in said for w in core(n))]
        folder = source_in(quote, known["folders"])
        if folder is None:
            folder = next((f for f in known["folders"] if re.search(rf"(?<! to)(?<! into)(?<! in to the) {re.escape(_plain(f.rsplit('/', 1)[-1]))} ", said)), None)
        named = [n for n in named if " " in _plain(n.stem)] or ([] if folder is not None else named)
        if named or folder is not None:
            f = {"q": quote if quote in text and len(quote) < 200 else "", "do": "find", "if": "always", "folder": named[0].folder if named else folder, "names": ";".join(dict.fromkeys(n.base for n in named if n.folder == named[0].folder)) if named else names_in(quote, known["files"]) or "*",
                 "subfolders": False, "age": "any", "age_n": 0}
            return [*steps[:first], f, *steps[first:]]
    return steps


def clause_of(do: str, given: dict, text: str) -> str:
    """The words behind a choice of files for which the model has quoted a name of the folder and not the person."""
    if do == "check":
        return next((q["q"] for q in questions(text)), "")
    words = [w for w in re.findall(r"[A-Za-z]{4,}", f"{given.get('names')} {given.get('folder')}".casefold()) if w not in ("xlsx", "docx")] if do == "find" else []
    return next((c.strip(" -*") for w in words for c in re.split(r"[;\n]|[.,:]\s", text) if re.search(rf"(?i)\b{re.escape(w)}", c)), "")[:200]


_ACT = re.compile(r"(?i)\b(?:mov|cop(?:y|ies)|zip|pack|renam|delet|remov|throw|clear|bin\b|sort|order|add|total|sum|averag|count|sav|put|mak|writ|draft|tell|let me|remind|split|join|merg|combin|keep only|only|just|leave out|drop|exclud|includ|list|show|send|e-?mail|print|attach|number|check|creat|give|need|want|like)\w*")


def is_wish(piece: str, steps: list[dict]) -> bool:
    """Is this left-over sentence worth a word? Not "It should sit next to the others", and not where the folder or the columns it speaks of are in the flow."""
    if not _ACT.search(piece) or re.search(r"(?i)^(?:nothing|none of)\b|\b(?:do|does) nothing\b", piece) or re.search(r"(?i)\btake\b.*\bout\b|\bremove|\bdelete", piece) and any(s["do"] == "trash" or s["set"].get("remove") for s in steps):
        return False
    places = {str(s["set"].get(k) or "").split("/{")[0].casefold() for s in steps for k in ("to", "name", "folder")} - {""}
    said = re.search(r"\b(?:in|into|to|under) ([A-Z][\w&]*(?:[ /][\w&]+)*)\W*$", piece)
    if said and any(p == said[1].casefold() or p.startswith(said[1].casefold() + "/") for p in places):
        return False
    return not (re.search(r"(?i)\bcolumns?\b", piece) and any(s["do"] == "save" and s["set"].get("columns") for s in steps))


def _flat(text: str) -> str:
    return re.sub(r"[\W_]+", "", text.casefold())


def _piece(text: str, at: int, end: int) -> str:
    """The clause around a place in the request."""
    end = at + len(text[at:end].rstrip(" ,.;:"))
    a = max([0] + [m.end() for m in re.finditer(r"[.;!?](?=\s)|\n|,(?=\s)", text[:at])])
    b = next((m.start() for m in re.finditer(r"[.;!?](?=\s|$)|\n|,(?=\s)", text[end:])), len(text) - end) + end
    return text[a:b].strip(" ,.;:")[:120]


def tried(text: str, flow: dict, deeds: list[dict], known: dict) -> list[str]:
    """The draft was worked out on the real folder, without touching it: does every file come out that the request calls by its name, and where it says?"""
    made = [str(d.get("to") or "") for d in deeds if d.get("to")]
    if not made:
        return []
    out, low = [], [m.casefold() for m in made]
    fixed = [re.sub(r"\{(\w+)\}", lambda m: str(known["day"].get(m[1], m[0])), str(s["set"].get(k) or "")).casefold() for s in flow["steps"] for k in ("name", "to") if (s["do"], k) != ("mail", "to")]
    there = {n.base.casefold() for n in known["files"]}
    for at, name in file_names(text, {n.base for n in known["files"]}, "xlsx|csv|txt|eml|zip|pdf|docx|bmp|jpg|png"):
        base = name.rsplit("/", 1)[-1].casefold()
        if base in there or not re.search(r"\w", base.rpartition(".")[0]) or re.search(r"(?i)[({<\[]|\b(?:date|month|year|today|number|name)\b|_(?:date|month|name|number)", base):
            continue
        right = [m for m in [*low, *fixed] if (whole := m.rsplit("/", 1)[-1]) == base or whole.endswith(f" {base}") and whole in text.casefold()]          # "Due in December.xlsx"
        if not right or "/" in name and not any(m.endswith(name.casefold()) for m in right):
            out.append(_piece(text, at, at + len(name)))
        elif "/" not in name and (m := re.search(rf"{re.escape(name)}{QUOTE}?\s+(?:in|into|to|under)\s+(?:the\s+)?{QUOTE}?({'|'.join(re.escape(f) for f in sorted(filter(None, known['folders']), key=len, reverse=True)) or 'x^'})\b(?!/)", text)) and not any(x.startswith(m[1].casefold() + "/") for x in right):
            out.append(_piece(text, m.start(), m.end()))
    for m in _PATH.finditer(re.sub(r"[\w& /.-]*\.\w{3,4}\b", lambda x: " " * len(x[0]), text)):          # "the December ones go into Scans/2026-12"
        path = m[0].casefold()
        if not any(x.startswith(path) for x in [*low, *fixed]) and m[0] not in known["folders"] and re.search(r"(?i)\b(?:to|into|in|inside|under|as|folder|like)\s+(?:the\s+|a\s+)?(?:new\s+)?(?:folder\s+)?(?:called\s+)?[“\"‘']?$", text[:m.start()]):
            out.append(_piece(text, m.start(), m.end()))
    for d in deeds:          # two steps that write the same thing: one of them is too many
        twin = re.fullmatch(r"(.+)_\d+(\.\w+)", str(d.get("to") or ""))
        first = next((o for o in deeds if twin and o.get("to") == twin[1] + twin[2] and o.get("step") != d.get("step")), None)
        if first:
            out.append(next((s["from"] for s in flow["steps"] if s["id"] == d.get("step") and s["from"]), str(d["to"]))[:120])
            break
    return list(dict.fromkeys(x for x in out if len(x) > 3))[:4]


def unsure(text: str, flow: dict, known: dict, cannot: list[str]) -> list[str]:
    """What the request says and the finished flow does not show: a name, a heading, a figure, a question, a second time. The person is told: a remark too many is better than a gap that nobody sees."""
    steps, out = flow["steps"], []
    if not steps:
        return []
    values = [str(x) for s in steps for v in s["set"].values() for x in (v if isinstance(v, list) else [v]) if x not in (None, "", False, True)]
    shown = "\n".join([re.sub(r"\{(\w+)\}", lambda m: str(known.get("day", {}).get(m[1], "\ue000")), v) for v in values] + values + cannot).casefold()

    def tell(at: int, end: int) -> None:
        piece = _piece(text, at, end)
        if len(piece) > 3 and not any(piece in x or x in piece for x in [*out, *cannot]):
            out.append(piece)

    there = {n.base.casefold() for n in known["files"]}
    renames = any(s["do"] == "rename" or s["do"] in ("move", "copy") and s["set"]["name"] or s["set"].get("split") for s in steps)
    for at, name in file_names(text, {n.base for n in known["files"]}):          # every name that is written out is a file to be made, or one to be found
        base = name.rsplit("/", 1)[-1].casefold()
        stem = re.split(r"[({]", base.rpartition(".")[0])[0].strip(" _-")
        if stem and stem not in shown and not renames and not (base in there and any(engine.fits(n.base, engine.patterns(s["set"]["names"], known.get("day", {}))) for s in steps if s["do"] == "find" for n in known["files"] if n.base.casefold() == base)):
            tell(at, at + len(name))
    bare = without_names(text, known)
    for m in _PATH.finditer(text):          # Reports/Customers, Scans/2026-12
        first = m[0].casefold().split("/")
        if "/".join(first[:-1]) not in shown and not re.search(r"/\d+$|\band/or\b", m[0]):
            tell(m.start(), m.end())
    for f in known["folders"]:          # "in Stock", and no step knows this folder
        for m in re.finditer(rf"\b(?:in|into|to|from) (?:the )?{QUOTE}?{re.escape(f)}{QUOTE}?(?![\w/])", bare):
            if f.casefold() not in shown:
                tell(m.start(), m.end())
    for at, w in quoted(text):          # words that are to be told, or a name
        if len(w.split()) > 1 and _flat(w) not in _flat("\n".join(values)) and not re.search(r"(?i)[({]|\b(?:date|month|year|number)\b|\.\w{3,4}$", w) and not any(w in c for c in cannot):
            tell(at, at + len(w))
    figures = {re.sub(r"\.0+$", "", x) for v in values for x in re.findall(r"\d+(?:\.\d+)?", v.replace(",", ""))}
    if not any(s["do"] not in ("find", "read", "keep", "sort", "sum", "dedupe", "check") for s in steps):          # it looks, and does nothing
        return [_piece(text, 0, 1)]
    folders = [f.casefold() for f in known["folders"]]
    for s in steps:          # files that go where nobody has said
        place = re.split(r"\{", str(s["set"].get("to") if s["do"] in ("move", "copy") else s["set"].get("name") or "").rpartition("/")[0] if s["do"] in ("zip", "save") else str(s["set"].get("to") or ""))[0].strip("/ ").casefold() if s["do"] in ("move", "copy", "zip", "save") else ""
        if place and place.split("/")[-1] not in text.casefold() and not (s["do"] == "save" and place in folders):
            tell(max(0, text.find(s["from"])), max(0, text.find(s["from"])) + len(s["from"]) or 1)
    ages = {x for s in steps if s["do"] == "find" for k in ("older", "newer") if (n := s["set"].get(k)) for x in ((n, s["set"]["unit"]), *([(n // 7, "week")] if s["set"]["unit"] == "day" and n % 7 == 0 else []), *([(n * 7, "day")] if s["set"]["unit"] == "week" else []), *([(2, "fortnight")] if n == 2 else []))}
    for m in re.finditer(rf"(?i)\b(?P<n>\d+|{_WORD}|half a|a)\s+(?:\w+\s+)?(?P<u>day|week|month|year)s?\b(?!['’]|\s+(?:left|of holiday|holiday))", bare):          # "keep only the last 8 weeks"
        if re.search(r"(?i)\b(?:last|past|than|over|for|within|least)\s+(?:the\s+)?$", bare[:m.start()]) and steps[0]["do"] == "find" and not any(u == m["u"].lower() for _, u in ages) and not ages:
            tell(m.start(), m.end())
    for m in re.finditer(rf"(?i)\b(?:before|since|after|from)\s+(?:the\s+)?(?:{dates.ANY}|\d{{1,2}}(?:st|nd|rd|th)?(?: of)? {MONTH})", bare):          # files by a date: there is only an age
        if not any(s["do"] in ("keep", "read") for s in steps):
            tell(m.start(), m.end())
    if (m := re.search(r"(?i)\btoday['’]s (?!date\b)\w+", bare)) and any(s["do"] == "find" for s in steps) and not ages and not any(re.search(r"\{today|\{yyyymmdd", str(s["set"].get("names"))) for s in steps):
        tell(m.start(), m.end())
    for m in re.finditer(rf"£\s?({_D})", bare):
        if float(number(m[1])) not in {float(re.sub(r"\.0+$", "", x)) for v in values for x in re.findall(r"\d+(?:\.\d+)?", v.replace(",", ""))} and not any(abs(float(x) - float(number(m[1]))) <= .011 for v in values for x in re.findall(r"\d+(?:\.\d+)?", v.replace(",", ""))):
            tell(m.start(), m.end())
    if (m := re.search(r"(?i)\b(?:zero|nought|out of stock|sold out|none left)\b", bare)) and any(s["do"] == "read" for s in steps) and not any(s["do"] == "keep" and str(s["set"]["value"]) in ("0", "1") for s in steps):
        tell(m.start(), m.end())
    kept, clocks = any(s["do"] in ("keep", "check") for s in steps), say_when.times_en(say_when.bare(text))          # "half past nine" is no figure
    for m in re.finditer(rf"(?i)\b{_OP}\s+(?P<v>{_N}|(?:{_WORD})\b)(?!\s*(?:mb|meg\w*|gb|kb)\b)|(?P<v2>{_N})\s*{_TAIL}", bare):          # more than 5, £300 or more
        n = float(number(m["v"] or m["v2"]))
        if not any(a <= m.start("v") < b or a <= m.start("v2") < b for a, b, _ in clocks) and not any(abs(float(x) - n) <= 1 for x in figures) and (kept or any(s["do"] == "read" for s in steps)) and not re.search(r"(?i)\b(?:at|by|before|after|past)\s*$|\d$", bare[max(0, m.start() - 8):m.start()]) and not re.match(r"\s*(?:minutes|days?|weeks?|months?|years?|o'clock|am|pm)\b", bare[m.end():]):
            tell(m.start(), m.end())
    opened_, heads = opened([{"do": "find", "q": "", **{"folder": s["set"]["folder"], "names": s["set"]["names"], "subfolders": s["set"]["deep"]}} for s in steps if s["do"] == "find"], known), []
    if opened_ and any(s["do"] in ("read", "keep", "save") for s in steps):
        heads = [h for h in dict.fromkeys(x for hs in opened_["heads"].values() for x in hs) if " " in h]          # "Reorder level" is no ordinary word
        for h in heads:
            m = re.search(rf"(?i)\b{re.escape(h)}\b(?!/)", bare)
            if m and h.casefold() not in shown and m[0].split(" ")[-1] not in known["folders"]:          # "put it in Stock" is no heading "In stock"
                tell(m.start(), m.end())
        saves, sums = [s["set"] for s in steps if s["do"] == "save"], any(s["do"] == "sum" for s in steps)
        named = [h for hs in opened_["heads"].values() for h in hs]
        for m in re.finditer(rf"(?i)(?:{_heads(named) or 'x^'})(?:\s*(?:,|and\b|&)+\s*(?:the\s+)?(?:{_heads(named) or 'x^'}))+", bare):          # "with invoice, due and amount", and all columns are saved
            if saves and not sums and not any(v["columns"] for v in saves):
                tell(m.start(), m.end())
        for kind, said in cells_of(known | opened_).values():          # Ashcombe and Dunmere, Reminded: a word of the table that no step uses
            for w in said if kind == "word" and len(said) > 1 else ():
                for form, whole in _forms(w):
                    m = re.search(rf"(?i)(?<![\w@./]){re.escape(form)}(?![\w@/]|\.\w)", bare)
                    if m and whole and not re.fullmatch(_COMMON, form) and form.casefold() not in (f.casefold() for f in known["folders"]) and form.casefold() not in shown and not re.search(r"(?i)\b(?:all|every|each|any|to|tell|ask|dear)\b[^.;,\n]{0,24}$", bare[:m.start()]):
                        tell(m.start(), m.end())
    asked = [q for q in questions(text) if not any(q["q"] in c for c in cannot)]
    checks = [s["id"] for s in steps if s["do"] == "check"]
    if asked and asked[0]["op"] != "else" and any(q["op"] == "else" for q in asked) and not (any(set(s["after"]) & set(checks) for s in steps) and any(s["when"] == "else" for s in steps)) and not re.search(r"(?i)\b(?:do|does) nothing\b|\bnothing (?:needs|has) to\b", text):
        tell(asked[0]["at"], asked[0]["end"])
    if (old := age_in(bare)) and any(s["do"] == "find" for s in steps) and not any(s["set"].get("older") or s["set"].get("newer") for s in steps if s["do"] == "find") and (m := re.search(rf"(?i)\b(?:{'older|more than|over|untouched|not' if old[0] == 'older' else 'last|past|newer|recent'})\b[^.;,\n]*\b(?:day|week|month|year|fortnight)s?\b", bare)):
        tell(m.start(), m.end())
    times = [t for _, _, ts in clocks for t in ts]
    hours = flow["schedule"].split()[1].split(",") if flow["schedule"] else []
    if hours and len(set(times)) > len(hours):
        for at, end, ts in clocks:
            if not any(str(int(t[:2])) in hours for t in ts) or len(ts) > len(hours):
                tell(at, end)
    return out[:4]


def as_table(steps: list[dict], known: dict) -> None:
    """"I need the CSV as an Excel file, same name": that is no renaming, the table has to be read and saved."""
    for s in steps:
        find = next((o for o in reversed(steps[:steps.index(s)]) if o["do"] == "find"), None)
        name = str(s.get("name") or s.get("new_name") or "") if s["do"] in ("rename", "copy", "move") else ""
        if find and re.search(r"(?i)\.(?:xlsx|csv)$", name) and only_tables(find, known) and not any(n.base.casefold().endswith(name[name.rindex("."):].casefold()) for n in chosen(find, known["files"])):
            place = str(s.get("to") or find.get("folder") or "").strip("/")
            s |= {"do": "save", "name": name if "/" in name else f"{place}/{name}".lstrip("/"), "one_file_per": "", "columns": []}


def no_tables(find: dict, known: dict) -> bool:
    """PDFs and pictures: what the model wants to do with a table there comes to nothing."""
    here = chosen(find, known["files"])
    return bool(here) and not any(n.suffix.lower() in (".xlsx", ".xlsm", ".csv", ".tsv", ".txt") for n in here)


def only_tables(find: dict, known: dict) -> bool:
    here = chosen(find, known["files"])
    return bool(here) and all(n.name in known["heads"] for n in here)


def files(find: dict, steps: list[dict], text: str, known: dict) -> None:
    """Size, what is left out, and a folder or a name that does not hold what was asked for."""
    if find.get("fixed"):          # the folder of the copies, which may not be there yet: never the one that they were taken from
        return
    find["names"] = re.sub(r"([^;{}]*)\{([\w*]+(?:\s*,\s*[\w*]+)+)\}([^;]*)", lambda m: ";".join(m[1] + e.strip() + m[3] for e in m[2].split(",")), str(find.get("names") or "*"))          # Sales_*.{csv,xlsx}
    names = [n.strip() for n in str(find.get("names") or "*").replace("\\", "/").split(";") if n.strip()]
    if len({n.rpartition("/")[0] for n in names}) == 1 and "/" in names[0] and not find.get("folder"):          # Sales/*.csv;Sales/*.xlsx
        find["folder"], find["names"] = names[0].rpartition("/")[0], ";".join(n.rpartition("/")[2] for n in names)
    alone, quote = sum(o["do"] == "find" for o in steps) == 1, str(find.get("q") or "")
    after = steps[steps.index(find) + 1:]
    after = after[:next((i for i, o in enumerate(after) if o["do"] == "find"), len(after))]
    if after and after[0]["do"] in ("move", "copy", "zip", "trash") and known["files"]:          # "contracts with final in the name go to ...", and the model takes all contracts
        named = names_in(str(after[0].get("q") or ""), known["files"])
        if re.search(r"\w\*|\*\w", re.sub(r"\*\.\w+", "", named)) and chosen(find | {"names": named}, known["files"]) and _word_of(named.split(";")[0]) not in _word_of(str(find.get("names") or "")):
            find["names"] = named
    kinds = kinds_in(re.split(r"(?i)\b(?:to|into)\b", str(after[0].get("q") or ""))[0]) if after and after[0]["do"] in ("move", "copy", "zip", "trash") else []
    now = {p.rpartition(".")[2].lower() for p in str(find.get("names") or "*").split(";")}
    if kinds and set(kinds) < now and all(re.fullmatch(r"\*\.\w+", p.strip()) for p in str(find.get("names")).split(";")):          # "PDFs to Inbox/PDF, spreadsheets to ...", and the model takes all kinds at once
        find["names"] = ";".join(f"*.{e}" for e in kinds)
    find["bigger_mb"] = size_in(quote) or (size_in(text) if alone else 0)
    if find.get("age") == "newer" and find["age_n"] and any(o["do"] in ("move", "trash", "zip") for o in after) and re.search(r"(?i)\b(?:leave|keep|except|apart from|but not|not|stay)\b[^.;\n]*\b(?:last|past|newer|less than|under)\b", quote + " " + text) and re.search(r"(?i)\bolder|\bthe (?:rest|others)|\beverything (?:else|before)|\bexcept|\bapart from|\bbut not", text):
        find["age"] = "older"          # "leave those of the last 7 days, but the older ones ..."
    if not known["files"]:
        return
    _this_month(find, quote, known)
    here = [n for n in known["files"] if n.folder == str(find.get("folder") or "") or find.get("subfolders")]
    if not chosen(find, known["files"]) and chosen(find | {"names": ";".join(p if p[:1] in "*!" else f"*{p}" for p in str(find.get("names") or "*").split(";"))}, known["files"]):          # Tindlewood_draft*, and the files are called "Supply agreement Tindlewood_draft"
        find["names"] = ";".join(p if p[:1] in "*!" else f"*{p}" for p in str(find.get("names") or "*").split(";"))
    if not chosen(find, known["files"]):          # Sales_Wexcliffe_202611.csv, and it is an .xlsx
        stems = [n for p in str(find.get("names") or "").split(";") for n in known["files"] if n.stem.casefold() == p.strip().rpartition(".")[0].casefold()]
        if stems:
            find["folder"], find["names"] = stems[0].folder, ";".join(n.base for n in stems if n.folder == stems[0].folder)
    if not chosen(find, known["files"]):          # the model put the files into another folder, or gave a name that is not there
        named = source_in(quote, known["folders"]) if quote else None
        named = source_in(text, known["folders"]) if named is None else named
        places = [f for f in dict.fromkeys(([named] if named is not None else []) + [n.folder for n in known["files"]]) if chosen(find | {"folder": f}, known["files"])]
        if places and (places[0] == named or len(places) == 1):
            find["folder"] = places[0]
        elif here and names_in(quote, here):
            find["names"] = names_in(quote, here)
    for a in after:          # "one folder per month", and the model wrote the month as the new name
        if a["do"] in ("move", "copy") and (per := re.search(r"(?i)\bfolders? (?:per|for each|for every|by) (?:calendar )?(month|year|day)\b|\b(month|year|dai)ly (?:sub-?)?folders?\b|\b(?:by|per) (month|year)\b", text)):
            unit = next(g for g in per.groups() if g).lower()
            word = "file_year" if unit == "year" else "file_date" if unit in ("day", "dai") else "file_month_name" if re.search(rf"/(?:{MONTH}) 20\d\d\b", text) else "file_month"
            if re.fullmatch(r"(?:\{file_\w+\}|[-_ ./])*(?:\w{3,4})?", str(a.get("new_name") or "")):
                a["new_name"] = ""
            if unit in ("month", "year"):          # the month of each file, not the one of today
                a["to"] = re.sub(r"\{(?:month|yyyymm)\}|\{year\}-\{mm\}", "{file_month}", re.sub(r"\{month_name\}", "{file_month_name}", str(a.get("to") or "")))
            if not re.search(r"\{file_|\{(?:year|month|today|yyyymmdd)|year|month|date|20\d\d-\d\d", str(a.get("to") or "")):
                a["to"] = f"{str(a.get('to') or '').strip('/')}/{{{word}}}".strip("/")
    if not chosen(find, known["files"]) and any(o["do"] in ("read", "keep", "dedupe", "sort", "sum", "save") for o in after) and (name := source_table(text, known, str(find.get("folder") or ""))):
        find["folder"], _, find["names"] = name.rpartition("/")
    if after and not any(o["do"] in ("move", "copy", "zip", "trash", "rename") for o in after) and not only_tables(find, known):          # "the invoices that are marked Reminded" stand in a table, and are no PDFs
        marked = [n for n, cells in known.get("cells", {}).items() if any(kind == "word" and 1 < len(words) < 13 and any(re.search(rf"(?i)\b(?:marked|status|still|category|department|are|is) (?:as )?{QUOTE}?{re.escape(w)}\b", text) for w in words) for kind, words in cells.values())]
        if len(marked) == 1:
            find["folder"], _, find["names"] = marked[0].rpartition("/")
    if any(o["do"] in ("read", *_RANK, "save") for o in after):
        _both_kinds(find, text, known)
    rest = _STAY.sub("", quote)          # "don't touch anything that isn't xlsx" chooses nothing
    spare = left_out(rest, here)
    if spare and re.search(r"(?i)\b(?:everything|anything|whatever|all (?:the )?(?:files|others?)|the rest|the others?|the lot|(?:any|every) (?:other )?file)\b", rest) and not kinds_in(_NOT_IN.sub("", _BUT.sub("", rest))) and chosen(find | {"names": ";".join(["*", *spare])}, known["files"]):
        find["names"] = ";".join(["*", *spare])
    if str(find.get("q") or "") in text and len(chosen(find, known["files"])) > 1 and not any(o["do"] == "read" for o in after):
        narrowed(find, known)
    taken = chosen(find, known["files"])
    if len(taken) == 1 and quote in text and "*" not in str(find.get("names")):          # "the final version of the supply agreement", and the model took the draft
        words = {w.removesuffix("s") for w in re.findall(r"[a-z]{4,}", quote.casefold())} - {"file", "version", "copy", "from", "with", "folder", "move", "into"}
        fit = sorted(((sum(w in n.stem.casefold() for w in words), n) for n in here), key=lambda x: -x[0])
        if len(fit) > 1 and fit[0][0] > max(fit[1][0], sum(w in taken[0].stem.casefold() for w in words)):
            find["names"], taken = fit[0][1].base, [fit[0][1]]
    acts = any(o["do"] in ("move", "trash", "rename") or o["do"] == "zip" and o.get("remove_originals") for o in after)
    for p in left_out(text if alone else quote, here, acts):
        if p not in str(find.get("names")) and any(engine.fits(n.base, [p[1:]]) for n in taken) and chosen(find | {"names": f"{find.get('names') or '*'};{p}"}, known["files"]):
            find["names"] = f"{find.get('names') or '*'};{p}"
            taken = chosen(find, known["files"])


_WHERE = r"(?:the |our |my |this )?"
TOP = re.compile(r"(?i)^(?:the )?(?:top|main|root|same)\b|\btop (?:folder|level)|\btop$")


def source_in(quote: str, folders: list[str]) -> str | None:
    """The folder that something is taken from: not the one it goes to."""
    if re.search(r"(?i)\b(?:top|main|root) (?:folder|level)\b|\bnot in (?:a|any) (?:sub)?folder|\boutside any (?:sub)?folder", quote):
        return ""
    for f in sorted(folders, key=len, reverse=True):
        base = re.escape(f.rsplit("/", 1)[-1])
        if re.search(rf"(?i)(?<!\w)(?:in|from|inside|within|under|of|out of|through|at|check|open|take|look at|tidy|tidy up|clear out|empty) {_WHERE}{QUOTE}?{base}{QUOTE}?(?!\w)|(?<!into )(?<!to )(?<!into the )(?<!to the )(?<!into a )(?<!to a )(?<!new )(?<!called )(?<!\w){QUOTE}?{base}{QUOTE}? (?:folder|directory)\b", quote):
            return f
    return None


# ---------------------------------------------------------------- names of files
_NAMING = r"as|called|named|titled|to|into|name it|call it"
_MARK = re.compile(rf"(?i)(?<![\w'’/])(?:{_NAMING}|(?:call|name) (?:it|this|that|them|the (?:\w+ ){{0,3}}?(?:file|copy|table|list|sheet|result|zip|draft|spreadsheet|one)s?|the \w+)|for example|for instance|example|e\.g\.|eg|such as|in|it|file|with|from|of|for|and|then|the|a|an|like|so|both|is|are|be|open|take|read|use|join|sort|copy|move|makes?|keep|check|print|put|zip|pack|save|write|rename|attach|e-?mail|send|=|->|→)(?=\s)")


def whole_path(name: str, text: str, folders: list[str], bare: bool = False) -> str:
    """Contracts/Signed, of which the model has kept only "Signed"."""
    first = name.split("/")[0]
    if re.fullmatch(r"\{(?:file_)?(?:year|month|month_name|date)\}", first) and (m := re.search(rf"([A-Za-z][\w&-]*(?: [\w&-]+)*(?:/[\w& -]+)*)/(?:20\d\d(?:-\d\d)*|{MONTH} 20\d\d)\b(?!\.)", text)):          # "the December ones go into Scans/2026-12"
        known = next((f for f in sorted(folders, key=len, reverse=True) if re.search(rf"(?i)(?<!\w){re.escape(f)}$", m[1])), None)
        return f"{known or re.split(r' (?:to|into|in|under) ', ' ' + m[1])[-1].strip()}/{name}"
    if "/" not in name and not bare and re.search(r"\.\w{3,4}$", name) and (m := re.search(rf"{re.escape(name.split('{')[0])}[^\s,;]*{QUOTE}?\s+(?:in|into|to|under)\s+(?:the\s+)?{QUOTE}?({'|'.join(re.escape(f) for f in sorted(filter(None, folders), key=len, reverse=True)) or 'x^'})\b(?!/)", text)):          # a text file called Read me.txt in Stock
        return f"{m[1]}/{name}"
    if "/" not in name and not bare and re.search(r"\.\w{3,4}$", name) and (m := re.search(rf"\b(?:in|into|to|under)\s+(?:the\s+)?{QUOTE}?({'|'.join(re.escape(f) for f in sorted(filter(None, folders), key=len, reverse=True)) or 'x^'}){QUOTE}?(?:\s+folder)?,?\s+(?:and\s+|then\s+)?(?:(?:name|call)\s+(?:it|them|the \w+)|as|called|named|with the name)\s+{QUOTE}?{re.escape(name.split('{')[0])}", text)):          # "in Finance, name it Petty cash.csv"
        return f"{m[1]}/{name}"
    if not first or "{" in first or first in folders or "/" not in text:
        return name
    m = re.search(rf"([\w&][\w& -]*(?:/[\w& -]+)*)/{re.escape(first)}(?![\w])", text)
    if not m:
        return name
    known = next((f for f in sorted(folders, key=len, reverse=True) if re.search(rf"(?i)(?<!\w){re.escape(f)}$", m[1])), None)
    return f"{known or re.split(r' ', m[1].split('/')[0])[-1] + m[1][len(m[1].split('/')[0]):]}/{name}"


def file_names(text: str, there: set[str], ends: str = "xlsx|csv|txt|eml|zip") -> list[tuple[int, str]]:
    """Every name of a file with its ending, also one with blanks: "Unpaid over 1000.xlsx" in quotes, after "as" or "called", or because it exists."""
    out: list[tuple[int, str]] = []
    for m in re.finditer(rf"(?i)[^\s“”\"'()\[\],:;]+\.(?:{ends})\b(?!\w)", text):
        line = max(text.rfind("\n", 0, m.start()) + 1, out[-1][0] + len(out[-1][1]) if out else 0)
        before = text[line:m.start()]
        path = re.search(r"[\w&-]+(?:/[\w&-]+)*/(?![^/]*\b(?:as|called|named|name|call|saved?|and|then|to|into|put|write|make|with|zip)\b)[^/:;,\n]*$", before)          # HR/Lots of leave.xlsx
        quoted = re.search(r"[“\"‘']([^“”\"\n]*)$", before) if len(re.findall(r"[“”\"]", before)) % 2 or re.search(r"(?:^|[\s(])[‘'][^'’\"]*$", before) else None
        known = next((n for n in sorted(there, key=len, reverse=True) if (before + m[0]).casefold().endswith(n.casefold())), None)
        if quoted:
            start = line + quoted.start(1)
        elif known and text[m.end() - len(known):m.end()] == known:
            start = m.end() - len(known)
        else:
            cut = max((x.end() for x in re.finditer(r"[.!?,;:]\s|[(–]", before)), default=0)          # not over the end of a clause
            marks = [x for x in _MARK.finditer(before) if x.end() >= cut]
            naming = [x for x in marks if re.fullmatch(rf"(?i){_NAMING}|(?:call|name) .*|.*example|for instance|e\.g\.|eg|such as", x[0])]
            start = line + max(cut, (naming or marks)[-1].end() if marks else m.start() - line if not cut else cut)
        if path and not quoted and not known:
            start = min(start, line + path.start())
        start += len(text[start:]) - len(text[start:].lstrip())
        if not quoted and not known:          # "to Backup/Finance and save Total.xlsx"
            start += len((re.match(r".*\b(?:and|then)\s+(?:save|write|make|put|zip|pack|call|name)\s+(?:it\s+|them\s+|this\s+)?(?:as\s+|to\s+|in\s+|into\s+)?(?=[A-Z0-9])", text[start:m.end()]) or [""])[0])
        if not quoted and not known:          # "a text file Notice.txt", "so for today Backup/Finance 2026-12-14.zip"
            start += len((re.match(r"(?:[a-z]+ )+(?=[A-Z][\w&-]*(?: [\w&-]+)*/)|(?:(?:an?|the|one|new) )?(?:\w+ ){0,2}?(?:file|table|list|sheet|spreadsheet|workbook|zip|csv) (?=[A-Z0-9])", text[start:m.end()]) or [""])[0])
        if known and not quoted and re.fullmatch(r"(?i)[a-z' ]*", text[start:m.end() - len(known)]):          # "the stock list.xlsx" is Stock list.xlsx
            start = m.end() - len(known)
        out.append((start, text[start:m.end()].strip()))
    return out


def without_names(text: str, known: dict) -> str:
    """The same text with blanks where names of files stand: "Overtime over 45.xlsx" is no condition."""
    for at, name in file_names(text, {n.base for n in known.get("files") or []}):
        text = text[:at] + " " * len(name) + text[at + len(name):]
    return text


_NAMED = re.compile(rf"(?i)\b(?:renam\w*|re-?name|call(?:ed|ing)?|names?|like|as|to|numbered)\b[^“\"‘'\n]{{0,40}}{QUOTE}([^“”\"\n]{{3,80}}?){QUOTE}")
RENAMES = re.compile(r"(?i)\brenam|\bcall (?:it|them|each|the)|\b(?:new|other|different|proper|better) names?\b|\bnam(?:e|ed|ing) (?:it|them|each|after|like|as|the)\b|\b(?:in front|at the (?:front|start|beginning|end)) of (?:the |its |their |each |every )?(?:file ?)?names?|\b(?:in front|at the front|prefix|suffix)\b|\bnumber (?:them|the)\b|\bnumbered\b|\b(?:add|put) (?:the |today['’]s |a )?(?:date|number|month)\b|\bwith (?:the |today['’]s |a )?(?:date|number) (?:in|on|at)\b|\bso (?:that )?(?:it|they) (?:is|are|becomes?)\b|\bcopy (?:it )?as\b")


def renamed(name: str, text: str) -> bool:
    """Does the request want another name? It says so, or the name stands in it."""
    start = re.split(r"\{", name)[0].strip("_- ")
    return bool(RENAMES.search(text) or len(start) > 3 and start.casefold() in text.casefold())


def example_name(names: list[str], files: list, known: dict = {}) -> str:          # noqa: B006 - never changed
    """Invoice 1 2026-11-24.pdf, Invoice 2 2026-11-30.pdf: the dates stand in the names of files that are there, and the figures count."""
    days = {str(tokens.date_of(n.stem, None)) for n in files if tokens.date_of(n.stem, None)}
    counted = [m for n in names if (m := re.fullmatch(r"(.*?)(?<!\d)(0{0,2}1)(\D*)", n.rpartition(".")[0])) and "today" in known and known["today"] in m[1]]
    if counted:          # today's date and a running number: 2026-12-14_01.pdf
        m = counted[0]
        return m[1].replace(known["today"], "{today}") + {1: "{i}", 2: "{nn}"}.get(len(m[2]), "{n}") + m[3]
    stems = [s for s in (n.rpartition(".")[0] for n in names) if (d := re.search(r"20\d\d-\d\d-\d\d", s)) and d[0] in days and s not in {f.stem for f in files}]
    if not stems:
        return ""
    form = lambda s: re.sub(r"20\d\d-\d\d-\d\d", "{file_date}", s, count=1)          # noqa: E731
    first = form(stems[0])
    for other in map(form, stems[1:2]):
        for a, b in zip(re.finditer(r"(?<![\w{])(\d+)(?![\w}])", first), re.finditer(r"(?<![\w{])(\d+)(?![\w}])", other)):
            if int(b[1]) == int(a[1]) + 1:
                return first[:a.start()] + {1: "{i}", 2: "{nn}"}.get(len(a[1]), "{n}") + first[a.end():]
    return first


_FRONT = r"(?:in front|at the (?:front|start|beginning)|before (?:the|its|their|each))"
_ADDED = re.compile(rf"(?i)\b(?:start(?:s|ing)?|begin(?:s|ning)?) with (?P<a>{QUOTE}[^“”\"\n]{{1,30}}?{QUOTE}|(?:the |today['’]s )?date)|\b(?:put|add|stick|write|get)\s+(?P<b>{QUOTE}[^“”\"\n]{{1,30}}?{QUOTE}|(?:the |today['’]s )?(?:date|month))[^.;\n]{{0,30}}?(?:{_FRONT}|(?P<end>at the end|after (?:the|its|their|each)))|\b(?:end(?:s|ing)?) (?:in|with) (?P<c>{QUOTE}[^“”\"\n]{{1,30}}?{QUOTE}|(?:the |today['’]s )?date)")


def new_name(text: str, name: str = "", files: list | None = None) -> str:
    """Rename them to "Scan_date_number": the words of the person, if they speak of a date, a number or the old name. ``name``: what the model wrote."""
    m = next((m for m in _NAMED.finditer(text) if re.search(r"(?i)\b(?:date|number|name|month|year)\b|_(?:date|number|name)|\{", m[1]) and not re.search(r"\.(?:xlsx|csv|txt|eml|zip)$", m[1])), None)
    m = m or re.search(r"(?i)\b(?:to|as|like|called|names?)\s+((?:[a-z]+[_-])*(?:date|number|name|month)(?:[_-](?:[a-z]+))+|(?:[a-z]+[_-])+(?:date|number|name|month))\b", text)          # without quotes: Scan_date_number
    if m:
        return m[1]
    m = _ADDED.search(text)          # so that they start with "GRN "
    if m and re.fullmatch(r"[-_ ]*\{(?:today|yyyymmdd|yyyymm|month|file_date|file_month)\}[-_ ]*(?:\.\w+|\.?\{ext\})?", name):          # the date alone, and the old name forgotten
        token, gap = re.search(r"\{\w+\}", name)[0], (re.sub(r"\{\w+\}|\.\w+", "", name)[:1] or "_")
        return f"{{name}}{gap}{token}" if m["c"] or m["end"] else f"{token}{gap}{{name}}"
    if not m or not (";" in name or "{" not in name and any(n.stem in name for n in files or []) or not name):
        return ""
    said = m["a"] or m["b"] or m["c"]
    piece = said.strip("“”\"‘’'") if re.match(QUOTE, said) else "{today}" if "today" in said.lower() else "{file_month}" if "month" in said.lower() else "{file_date}"
    gap = "" if piece[-1:] in " _-" or piece[:1] in " _-" else " "
    return f"{{name}}{gap}{piece}" if m["c"] or m["end"] else f"{piece}{gap}{{name}}"


# ---------------------------------------------------------------- which rows
_CONN = r"(?:\s+(?:is|are|was|were|of|that|which|who|has|have|had|gone|got|fallen|dropped|falls|goes|runs|stands|at|currently|still|now|already|come|comes|to|being|figure|value|column|total|field|date|the)|'s|\s*[:=]|\s*\([^()]{1,12}\)){0,4}\s*"
_GE, _LE = r"at least|at or (?:above|over)|equal to or (?:more|greater) than|no less than|not less than|no fewer than|not fewer than|a minimum of|not below|not under|on or after", r"at most|at or (?:below|under)|equal to or (?:less|lower) than|up to|no more than|not more than|a maximum of|not over|not above|on or before|no later than"
_LT, _GT = r"(?:is |are |falls? |dropped |drops? )?(?:below|less than|under|lower than|fewer than|smaller than|before|earlier than|short of|beneath)", r"(?:is |are |goes |went )?(?:over|above|more than|greater than|higher than|bigger than|larger than|after|later than|exceed(?:s|ing)?|beyond|past|in excess of)"
_OP = rf"(?:(?P<ge>{_GE})|(?P<le>{_LE})|(?P<lt>{_LT})|(?P<gt>{_GT}))"
_THAN = re.sub(r"\(\?P<\w+>", "(?:", _OP)          # the same without names, to stand twice in one pattern
_TAIL = r"(?:(?P<more>or more|or over|or above|and up|and over|and above|or higher|or later|onwards|or longer|plus\b|\+)|(?P<less>or less|or fewer|or under|or below|or lower|or earlier))"
_MEASURE = r"(?:\s*(?:pounds?|quid|gbp|hours?['’]?|hrs?|days?['’]?|boxes|packs?|units?|items?|pieces|%|per cent))?"
_DAY = rf"(?:{dates.ANY}|(?<!\d)\d{{1,2}}(?:st|nd|rd|th)?(?: of)? {MONTH}(?! ?\d)|{MONTH} \d{{1,2}}(?:st|nd|rd|th)?(?![\d:])|today|yesterday)"
_TURN = {"contains": "not_contains", "not_contains": "contains", "<": ">=", ">": "<=", ">=": "<", "<=": ">", "=": "!=", "!=": "=", "empty": "not_empty", "not_empty": "empty"}
_AWAY = re.compile(r"(?i)\b(?:drop|remove|delete|throw out|leave out|leaving out|exclude|excluding|ignore|ignoring|skip|skipping|without|except(?: for)?|apart from|not the|get rid of|take out|strip out|lose|forget(?: about)?|not bother with|throw away|kick out|chuck out)\b[^.;\n]{0,60}$")


_NO_VALUE = "below|less|more|over|under|at|the|a|an|empty|blank|not|missing|before|after|between|in|older|greater|higher|lower|fewer|on|of|to|as|still|than|and|or|by|with|it|from|for|per|so|first|last"


def _heads(heads: list[str]) -> str:
    return "|".join(rf"(?<![A-Za-z]){re.escape(h)}(?=(?:s|es)?(?![A-Za-z]))" for h in sorted(heads, key=len, reverse=True))


def day_in(text: str, today: dt.date) -> str | None:
    """1 December -> the nearest one, 14/12/2026, today -> a value for a condition"""
    if text.strip().lower() in ("today", "yesterday"):
        return f"{{{text.strip().lower()}}}"
    if said := dates.day(text):
        return said
    near = [d for y in (today.year - 1, today.year, today.year + 1) if (d := dates.day(text, y))]
    return min(near, key=lambda d: abs((dt.date.fromisoformat(d) - today).days), default=None)


def cells_of(known: dict) -> dict[str, tuple[str, list[str]]]:
    """What stands in the columns of all tables that matter: number, date or word, and the words."""
    out: dict[str, tuple[str, list[str]]] = {}
    for name, heads in known["heads"].items():
        for h in heads:
            kind, said = known.get("cells", {}).get(name, {}).get(h, ("", []))
            before = out.get(h, (kind, []))
            out[h] = kind if before[0] == kind else "", list(dict.fromkeys(before[1] + said))
    return out


_COMMON = r"(?i).{1,2}|yes|none|others?|all|any|new|old|day|today|more|less|left|total|both|only|name|date|open|done"


def _forms(word: str) -> list[tuple[str, bool]]:
    """How people shorten what stands in a table: "Paper cups, 1,000" -> paper cups, "Tindlewood Stationers" -> Tindlewood."""
    out = [(word, True)] if len(word) > 2 else []
    head = re.split(r"[,(]", word)[0].strip()
    if head != word and len(head) > 3:
        out.append((head, False))
    if re.match(r"[A-Z]\w{4,} (?:& )?[A-Z]", word):
        out.append((word.split()[0], False))
    return out


def conditions(text: str, known: dict) -> list[dict]:
    """Every condition on rows that can be read off the request: with a heading of the table, and a value, a date or another heading."""
    cells = cells_of(known)
    heads, today = [h for h in cells if len(h) > 1], dt.date.fromisoformat(known["day"]["today"]) if "day" in known else dt.date.today()
    if not heads:
        return []
    one, back, out, text = _heads(heads), {h.casefold(): h for h in heads}, [], without_names(text, known)
    for at, end, _ in say_when.times_en(text):          # "10 past 9" is a time and no figure
        text = text[:at] + " " * (end - at) + text[end:]
    numbers = [h for h, (kind, _) in cells.items() if kind == "number"]
    money = [h for h in numbers if table._MONEY.search(h)]

    def add(m: re.Match, column: str, op: str, value: str, turn: bool = True) -> None:
        column, value = back[column.casefold()], value.strip().strip("“”\"‘’'").strip()
        other = back.get(value.casefold())
        if other == column or any(o["at"] < m.end() and m.start() < o["end"] for o in out):
            return
        before = re.split(r"[.;\n]\s", text[max(0, m.start() - 70):m.start()])[-1]
        if re.search(r"(?i)\bif\b[^,]*\b(?:total|sum|number|count|adds? up|comes? to)\b", before + m[0]):          # a question for a fork, not for rows
            return
        away = _AWAY.search(before)
        if turn and away and not re.search(r"(?i)\bkeep|\bonly\b", away[0]):          # "drop everything below ...": the others stay
            op = _TURN[op]
        if other:
            value = f"[{other}]"
        elif op in (">=", "<=", ">", "<"):
            if cells[column][0] == "word":          # "invoices over £1,000": not the number of the invoice is meant
                right = money if "£" in value or len(numbers) != 1 else numbers
                if len(right) != 1:
                    return
                column = right[0]
            value = number(value) if is_number(value) else day_in(value, today) or value
        elif op in ("empty", "not_empty") and cells[column][0] == "number":          # "no overtime" is a nought in the table
            op, value = "=" if op == "empty" else ">", "0"
        out.append({"q": m[0].strip(" ,"), "do": "keep", "column": column, "op": op, "value": value, "at": m.start(), "end": m.end()})
    v = rf"(?P<v>{_DAY}|{_N}|(?:the )?{QUOTE}?(?:{one}){QUOTE}?(?:s\b)?|(?:{_WORD})\b)"
    plain = lambda x: re.sub(r"(?i)^the ", "", x)          # noqa: E731
    sign = lambda m: ">=" if m["ge"] else "<=" if m["le"] else "<" if m["lt"] else ">"          # noqa: E731
    for m in re.finditer(rf"(?i)(?P<h>{one})(?:s\b)?{QUOTE}?{_CONN}(?:between|from) (?P<a>{_DAY}|{_N}){_MEASURE} (?:and|to|until|up to) (?P<b>{_DAY}|{_N})", text):
        for op, x in ((">=", m["a"]), ("<=", m["b"])):
            out.append({"q": m[0].strip(), "do": "keep", "column": back[m["h"].casefold()], "op": op, "value": number(x) if re.fullmatch(rf"(?i){_N}", x) else day_in(x, today) or x, "at": m.start(), "end": m.end(), "pair": True})
    for m in re.finditer(rf"(?i)(?P<h>{one})(?:s\b)?{QUOTE}?{_CONN}{_OP}\s+{v}", text):
        add(m, m["h"], sign(m), plain(m["v"]))
    for m in re.finditer(rf"(?i)(?P<h>{one})(?:s\b)?{QUOTE}?{_CONN}{v}{_MEASURE}\s*{_TAIL}", text):
        add(m, m["h"], ">=" if m["more"] else "<=", plain(m["v"]))
    for m in re.finditer(rf"(?i)\b{_OP}\s+(?P<v>{_N}|(?:{_WORD})\b){_MEASURE}\s+(?:(?:of|in|for|worth|on|annual|holiday|leave|left|still|remaining|the)\s+)*{QUOTE}?(?P<h>{one})", text):
        add(m, m["h"], sign(m), m["v"])
    for m in re.finditer(rf"(?i)(?P<v>{_N}|\b(?:{_WORD})\b){_MEASURE}\s*{_TAIL}{_MEASURE}\s+(?:(?:of|in|for|on)\s+)?(?:the )?{QUOTE}?(?P<h>{one})", text):
        add(m, m["h"], ">=" if m["more"] else "<=", m["v"])
    for m in re.finditer(rf"(?i)\b(?:{_OP}|(?P<than>(?:less|fewer|lower)(?: of)?(?: \w+)? than)|(?P<beats>(?:more|higher|greater)(?: of)?(?: \w+)? than))\s+(?:its |their |the )?{QUOTE}?(?P<h>{one})", text):          # "anything that has dropped below its reorder level": compared with the only other number
        others = [h for h in numbers if h != back[m["h"].casefold()]]
        if back[m["h"].casefold()] in numbers and len(others) == 1:
            add(m, others[0], "<" if m["than"] else ">" if m["beats"] else sign(m), m["h"])
    for m in re.finditer(rf"(?i)\b{_OP}\s+(?P<v>£\s?{_D})(?!\s*(?:mb|kb))|(?P<v2>£\s?{_D})\s*{_TAIL}", text):
        if len(money) == 1:          # an amount without a heading, and only one column that holds amounts
            add(m, money[0], (sign(m) if m["v"] else ">=" if m["more"] else "<="), m["v"] or m["v2"])
    days = [h for h, (kind, _) in cells.items() if kind == "date"]
    if len(days) == 1:          # "spent before 10 November": no heading, but only one column that holds days
        for m in re.finditer(rf"(?i)\bbetween (?:the )?(?P<a>\d{{1,2}})(?:st|nd|rd|th)? and (?:the )?(?P<b>\d{{1,2}})(?:st|nd|rd|th)?(?: of)? (?P<m>{MONTH})", text):
            for op, x in ((">=", m["a"]), ("<=", m["b"])):
                if day := day_in(f"{x} {m['m']}", today):
                    out.append({"q": m[0], "do": "keep", "column": days[0], "op": op, "value": day, "at": m.start(), "end": m.end(), "pair": True})
        for m in re.finditer(rf"(?i)\b(?:(?P<by>by|until|up to)|{_OP})\s+(?:the )?(?P<v>{_DAY})", text):
            if not re.search(r"(?i)\b(?:changed|modified|created|touched|files?)\b[^.;\n]{0,20}$", text[:m.start()]):
                add(m, days[0], "<=" if m["by"] else sign(m), m["v"])
    if len(money) == 1:          # between £300 and £600
        for m in re.finditer(rf"(?i)\b(?:between|from)\s+(?P<a>£\s?{_D})\s+(?:and|to)\s+(?P<b>£?\s?{_D})", text):
            if not any(o["at"] < m.end() and m.start() < o["end"] for o in out):
                out += [{"q": m[0], "do": "keep", "column": money[0], "op": op, "value": number(x), "at": m.start(), "end": m.end(), "pair": True} for op, x in ((">=", m["a"]), ("<=", m["b"]))]
    if len(days) == 1:          # "what we took in on 11 November"
        for m in re.finditer(rf"\b(?:on|for|of)\s+(?:the\s+)?(?P<v>\d{{1,2}}(?:st|nd|rd|th)?(?: of)? {MONTH})(?!\w)", text):
            if (day := day_in(m["v"], today)) and not re.search(r"(?i)\b(?:deliver|due|changed|modified)\w*\s*$", text[:m.start()]):
                add(m, days[0], "=", day)
    left = [h for h in numbers if re.search(r"(?i)stock|left|remaining|quantity|on hand", h)]
    for m in re.finditer(r"(?i)\b(?:(?:is|are|at) (?:at )?(?:zero|nought|0)|out of stock|sold out|(?:has|have) run out|none left)\b(?![.,:]?\d)", text):
        if len(left) == 1:
            add(m, left[0], "=", "0")
    pieces = [h for h in numbers if table._QUANTITY.search(h) and h not in money]
    if len(numbers) > 1 and len(pieces) == 1:          # "only where they bought more than 5", "sales of 10 or more": pieces, not pounds
        for m in re.finditer(rf"(?i)\b(?:bought|sold|ordered|sales of|orders of|took|used)\s+(?:{_OP}\s+(?P<v>{_N})|(?P<v2>{_N}){_MEASURE}\s*{_TAIL})(?!\s*(?:(?:\w+ )?(?:times|days?|weeks?|months?|pounds|quid)\b|[:.]\d))", text):
            if "£" not in m[0]:
                add(m, pieces[0], (sign(m) if m["v"] else ">=" if m["more"] else "<="), m["v"] or m["v2"])
    if len(numbers) == 1:          # "where we want more than 20"
        for m in re.finditer(rf"(?i)(?:\b{_OP}\s+(?P<v>{_N})|(?P<v2>\b{_N}){_MEASURE}\s*{_TAIL})(?!\s*(?:(?:\w+ )?(?:files?|rows?|lines?|pdfs?|scans?|reports?|days?|weeks?|months?|years?|mb|gb|kb|o'clock|am|pm|st|nd|rd|th)\b|%|[:.]\d|\s*(?i:{MONTH})\b))", text):
            if not re.search(r"(?i)\b(?:at|by)\s*$", text[max(0, m.start() - 4):m.start()]):
                add(m, numbers[0], (sign(m) if m["v"] else ">=" if m["more"] else "<="), m["v"] or m["v2"])
    for m in re.finditer(rf"(?i)(?P<h>{one})(?:s\b)?{QUOTE}?(?:\s+(?:is|are|was|column|field|cell|has|been|left|still)){{0,3}}\s+(?:(?P<no>not |n['’]t )?(?:empty|blank)|missing|not filled in|not been filled in|(?P<full>filled in))\b|\b(?:no|without an?|without any|nothing (?:in|under)|missing an?|an? (?:empty|blank)|(?:empty|blank))\s+(?:the )?{QUOTE}?(?P<h2>{one})", text):
        add(m, m["h"] or m["h2"], "not_empty" if m["no"] or m["full"] else "empty", "")
    for m in re.finditer(rf"(?i)(?P<h>{one})(?:s\b)?{QUOTE}?(?:\s+(?:is|are|date|dates|falls?|was|were|that|column)){{0,3}}\s+(?:in|from|during|for|of)\s+(?:(?P<rel>last|this) month|(?P<m>{MONTH})(?: (?P<y>20\d\d))?)(?!\s?\d)", text):
        year = int(m["y"]) if m["y"] else today.year - (month(m["m"]) > today.month) if m["m"] else 0
        if cells[back[m["h"].casefold()]][0] in ("word", "number"):          # "by branch for November": the name of a branch is no month
            continue
        add(m, m["h"], "month", ("{last_month}" if m["rel"].lower() == "last" else "{month}") if m["rel"] else f"{year}-{month(m['m']):02d}", False)
    for m in re.finditer(rf"(?i)(?P<h>{one})(?:\s+(?:column|field))?\s+(?:(?:is|are|=|equals|says|reads|shows|marked|set to|has)\s+)+(?P<no>not |n['’]t )?(?:the )?(?:[“\"‘'](?P<v>[^“”\"’'\n]{{1,60}})[”\"’'])|(?P<h2>{one})\s+[“\"‘'](?P<v2>[^“”\"’'\n]{{1,60}})[”\"’']", text):
        add(m, m["h"] or m["h2"], "!=" if m["no"] else "=", m["v"] or m["v2"])
    for h, (kind, said) in cells.items():
        if len(h) < 2 or kind == "date":
            for m in re.finditer(rf"(?i)(?P<h>{_heads([h])})(?:s\b)?{QUOTE}?(?:\s+(?:is|on|of|for|dated|date))*\s*[=:]?\s*(?P<v>{_DAY})(?!\s*(?:to|until|or|and up|onwards))", text) if len(h) > 1 else ():
                if day := day_in(m["v"], today):
                    add(m, h, "=", day)
            continue
        words = "|".join(re.escape(w) for w in sorted(said, key=len, reverse=True) if len(w) > 1) if said else rf"(?!(?:{_NO_VALUE})\b)[A-Za-z][\w-]*" if kind != "number" else ""
        if not words:
            continue
        link = r"(?:\s+(?:column|field|is|are|equals|says|reads|shows|marked|set|to|as|of|still|the|=))" + ("*" if said else r"*\s+(?:is|are|=|equals|says|marked)")          # without the words of the table only "status is open" counts, not "status open"
        for m in re.finditer(rf"(?i)(?P<h>{_heads([h])}){QUOTE}?{link}\s+(?P<no>not |n['’]t )?{QUOTE}?(?P<v>{words})(?!\w)" + (rf"|(?<!\w)(?P<v2>{words}) (?:{_heads([h])})(?!\w)" if said else ""), text):
            add(m, h, "!=" if m["no"] else "=", m["v"] or m["v2"])
    for h, (kind, said) in cells.items():          # "the IT and HR people", "Operations staff"
        words = "|".join(re.escape(w) for w in sorted(said, key=len, reverse=True) if len(w) > 1) if kind == "word" and 1 < len(said) < 30 else ""
        m = re.search(rf"(?<!\w)(?P<all>(?:{words})(?:\s*(?:,|and|or|&)+\s*(?:the\s+)?(?:{words}))*)\s+(?:people|staff|teams?|colleagues|departments?|employees)\b", text) if words else None
        if m and not any(o["column"] == h for o in out):
            away = _AWAY.search(re.split(r"[.;\n]\s", text[max(0, m.start() - 70):m.start()])[-1])
            out.append({"q": m[0], "do": "keep", "column": h, "op": "!=" if away and not re.search(r"(?i)\bkeep|\bonly\b", away[0]) else "=", "value": "; ".join(dict.fromkeys(re.findall(words, m["all"]))), "at": m.start(), "end": m.end()})
    for h, (kind, said) in cells.items():          # "everything for Hollowbrook Café": the name says which column is meant. Weak: it only counts where the draft has nothing on this column
        found = [(m, w, whole) for w in ([x for x in said if not re.fullmatch(_COMMON, x)] if len(said) > 1 else ()) for form, whole in _forms(w) if form.casefold() not in (f.casefold() for f in known.get("folders", [])) for m in re.finditer(rf"(?i)(?<![\w@.]){re.escape(form)}(?![\w@]|\.\w)", text)]
        found = [(m, w, whole) for m, w, whole in found if not any(a <= m.start() < a + len(q) and len(q.split()) > 2 for a, q in quoted(text)) and not re.search(r"(?i)\b(?:e-?mail|draft|letter|write|message|tell|let|ask|whats ?app|send|forward|text|ring|phone)\b[^.;,\n]{0,24}$", text[:m.start()])]
        several = list(dict.fromkeys(w for _, w, whole in sorted(found, key=lambda f: f[0].start()) if whole))
        spots = sorted({(m.start(), m.end()) for m, w, whole in found if whole})
        if 1 < len(several) < 6 and len(spots) == len(several) and not any(o["column"] == h for o in out) and all(re.fullmatch(r"(?i)\s*(?:,|and|or|&|/|\s)+\s*(?:the\s+)?", text[a[1]:b[0]]) for a, b in zip(spots, spots[1:])) and not all(any(w.casefold() in n.casefold() for w in several) for n in known["heads"]):          # "the IT and HR people"
            away = _AWAY.search(re.split(r"[.;\n]\s", text[max(0, spots[0][0] - 70):spots[0][0]])[-1]) or re.search(r"(?i)\bnot (?:for |from |in )?$", text[:spots[0][0]])
            out.append({"q": text[spots[0][0]:spots[-1][1]], "do": "keep", "column": h, "op": "!=" if away and not re.search(r"(?i)\bkeep|\bonly\b", away[0]) else "=", "value": "; ".join(several), "at": spots[0][0], "end": spots[-1][1]})
            continue
        if len({w for _, w, _ in found}) == 1 and not any(o["column"] == h for o in out):
            m, w, whole = found[0]
            before = len(out)
            no = re.search(r"(?i)(?:\bnot|n['’]t|\bnever)\s+(?:yet\s+|been\s+|marked\s+|as\s+|from\s+|by\s+|for\s+|in\s+|to\s+|already\s+)*$", text[:m.start()])
            add(m, h, ("!=" if no else "=") if whole else "not_contains" if no else "contains", w if whole else m[0], not no)
            if len(out) > before:
                out[-1]["weak"] = True
    due = next((h for h in heads if re.search(r"(?i)^due\b", h)), None)
    if due and not any(o["column"] == due for o in out):
        for m in re.finditer(r"(?i)\b(?:overdue|past (?:their |its |the )?due(?: date)?|already due|due date (?:has )?(?:passed|gone)|late (?:invoices|payers))\b", text):
            out.append({"q": m[0], "do": "keep", "column": due, "op": "<", "value": "{today}", "at": m.start(), "end": m.end()})
            break
    return sorted(out, key=lambda c: c["at"])


def opened(steps: list[dict], known: dict) -> dict:
    """The headings of the tables that this draft opens. "Name" and "Item" are ordinary words, so those of the other tables only confuse."""
    names = {n.name for f in steps if f["do"] == "find" for n in chosen(f, known["files"])}
    mine = {n: h for n, h in known["heads"].items() if n in names}
    return {"heads": mine, "cells": {n: c for n, c in known.get("cells", {}).items() if n in mine}} if mine else {}


def keeps(steps: list[dict], text: str, known: dict) -> list[dict]:
    """Conditions of the draft, compared with what stands in the tables: the column in which "Disputed" is really written, "paper cups" for "Paper cups, 1,000"."""
    cells, today = cells_of(known), dt.date.fromisoformat(known["day"]["today"]) if "day" in known else dt.date.today()
    back, out = {h.casefold(): h for h in cells}, []
    for s in steps:
        if s["do"] == "keep" and s.get("op") in ("empty", "not_empty") and not (str(s.get("q") or "") in text and re.search(r"(?i)\b(?:blank|empty|no|not|none|nothing|without|missing|yet|filled|has|have|any)\b|n['’]t\b", str(s.get("q") or ""))):          # "unpaid" is in the name of the table already
            continue
        if s["do"] != "keep" or s.get("op") in ("empty", "not_empty"):
            out.append(s)
            continue
        if re.fullmatch(r"\{\w+\}", str(s.get("value") or "")) and s.get("op") in (">=", "<=", ">", "<") and cells.get(back.get(str(s.get("column") or "").casefold(), ""), ("", []))[0] in ("number", ""):          # today's date in place of an amount
            said = {number(x) for x in re.findall(_N, str(s.get("q") or ""))}
            if len(said) != 1:
                continue
            s["value"] = said.pop()
        if s.get("value") is not None and not re.fullmatch(r"\{\w+\}|\[.+\]", str(s["value"]).strip()):          # small models put a bracket or a colon where the figure belongs
            clean = re.sub(r"^[^\w£$€(+-]+|[^\w%)+.!?]+$", "", str(s["value"]).strip())
            if not re.search(r"\w", clean):
                said = {number(x) for x in re.findall(_N, str(s.get("q") or ""))}
                if len(said) != 1:
                    continue
                clean = said.pop()
            s["value"] = clean
        value, column = str(s.get("value") or "").strip(), back.get(str(s.get("column") or "").strip().casefold(), str(s.get("column") or ""))
        kind, said = cells.get(column, ("", []))
        if cells and column not in cells and not any(k == "date" for k, _ in cells.values()) and (s.get("op") == "month" or re.search(r"(?i)^date$|\bmonth\b", column) or re.fullmatch(rf"(?i)20\d\d-\d\d(?:-\d\d)?|{MONTH}(?: 20\d\d)?", value)):          # the month is in the name of the file, and no column knows it
            continue
        if s.get("op") in ("=", "!=", "contains", "not_contains") and value and "{" not in value and value[0] != "[" and any(w for _, w in cells.values()):
            low, no = value.casefold(), s["op"] in ("!=", "not_contains")
            whole = [h for h, (_, w) in cells.items() if low in (x.casefold() for x in w)]
            inside = [h for h, (_, w) in cells.items() if any(low in x.casefold() for x in w)]
            if whole and (column not in whole or s["op"] in ("contains", "not_contains")):
                s |= {"column": column if column in whole else whole[0], "op": "!=" if no else "="}
            elif not whole and inside:
                s |= {"column": column if column in inside else inside[0], "op": "not_contains" if no else "contains"}
        elif s.get("op") == "month" and (m := re.search(rf"(?i)\b(?:in|for|during|from|of|this|last)\s+({MONTH})(?: (20\d\d))?(?!\s?\d)", text)):          # "in November", and the model took this month
            s["value"] = f"{int(m[2]) if m[2] else today.year - (month(m[1]) > today.month)}-{month(m[1]):02d}"
        elif s.get("op") == "month" and "{" not in value and not table.date(value) and (m := re.fullmatch(rf"(?i)({MONTH})(?: (20\d\d))?", value)):
            s["value"] = f"{int(m[2]) if m[2] else today.year - (month(m[1]) > today.month)}-{month(m[1]):02d}"
        elif kind == "date" and "{" not in value and value[:1] != "[" and not table.date(value) and (d := day_in(value, today)):
            s["value"] = d
        out.append(s)
    return out


def after_the_sum(steps: list[dict], text: str, known: dict) -> list[dict]:
    """"forget about anyone who comes to less than £2,500": that is a condition on what was added up, and stands right behind the sum."""
    total = next((s for s in steps if s["do"] == "sum"), None)
    if not total:
        return steps
    first, name = next(iter(total.get("columns") or []), ""), total.get("label") or next(iter(total.get("columns") or []), "")
    so = re.search(rf"(?i)\b(?:comes?|came|adds?|added) (?:up )?to\b[^.;\n]{{0,16}}\b{_THAN}|\b(?:in total|altogether|a total of|totals?|together) (?:of |is |are |that is )?{_THAN}|{_THAN}\s+{_N}(?:\s+\w+)?\s+(?:in total|altogether|all together|overall|combined|in all)\b", text)
    late = [s for s in steps if s["do"] == "keep" and s.get("op") in _TURN and (steps.index(s) > steps.index(total) and s.get("column") in (first, name) or so and s.get("column") == first)]
    rest = [s for s in steps if s not in late]
    for s in late:
        s["column"] = name
    late = [s for i, s in enumerate(late) if not any(s["op"] == o["op"] and str(s["value"]) == str(o["value"]) for o in late[:i])]
    at = rest.index(total) + 1
    return [*rest[:at], *late, *rest[at:]]


def _per(text: str, known: dict) -> dict | None:
    """"add up the sales per customer": with one column of money it is clear what is added up, also where its heading is not named."""
    cells = cells_of(known)
    one, back = _heads([h for h in cells if len(h) > 1]) or "x^", {h.casefold(): h for h in cells}
    numbers = [h for h, (kind, _) in cells.items() if kind == "number"]
    for part in re.split(r"[.;\n]\s", without_names(text, known)):
        by = re.search(rf"(?i)(?:\bper|(?<!sort )(?<!sorted )(?<!order )(?<!ordered )(?<!split )\bby|\bfor each|\bfor every|\beach|\bevery)\s+(?:single )?{QUOTE}?({one})", part)
        plain_ = [h for h in numbers if (table._QUANTITY.search(h) or table._MONEY.search(h)) and not re.search(r"(?i)price|cost|rate|level", h)]
        verb = re.search(rf"(?i)\b(?:{'|'.join(map(re.escape, plain_)) or 'x^'})\b(?=[^.;\n]{{0,24}}\bper\b)", part) if plain_ and re.search(r"(?i)\bper\b", part) and not _PART.search(part) and not re.search(r"(?i)\baverage\b", part) else None          # "quantity sold per item"
        verb = verb or re.search(r"(?i)\btotals?\b|\bsum\b|\badd(?:ed|ing|s)? (?:\w+ ){0,6}?(?:up|together)\b|\btot(?:ted)? up|\badd up\b|\bhow much\b|\baverage\b|\bon average\b", part)
        if by and verb and not (part[by.start():by.end()].lower().startswith("by") and cells[back[by[1].casefold()]][0] == "date"):          # "by date" is an order, "per date" a group
            named = [back[x.casefold()] for x in re.findall(rf"(?i){one}", part) if back[x.casefold()] in numbers]
            money = [h for h in numbers if table._MONEY.search(h)]
            columns = list(dict.fromkeys(named)) or (money if len(money) == 1 else numbers if len(numbers) == 1 else [])
            if columns:
                return {"q": part[min(by.start(), verb.start()):max(by.end(), verb.end())].strip(), "do": "sum", "by": [back[by[1].casefold()]], "how": "avg" if "average" in verb[0].lower() else "sum", "columns": columns, "label": "", "total_row": False}
    return None


_RANK = {"dedupe": 0, "keep": 1, "sum": 2, "sort": 3}


def in_order(steps: list[dict]) -> list[dict]:
    """Small models save first and sort afterwards. With one table and one file to be made there is only one sensible order: without repeats, the rows, the sum, the order."""
    mine = [s for s in steps if s["do"] in _RANK and s.get("if", "always") == "always"]
    if len(mine) < 1 or sum(s["do"] == "find" for s in steps) > 1 or sum(s["do"] == "save" for s in steps) > 1 or sum(s["do"] == "sum" for s in steps) > 1:
        return steps
    late = next((i for i, s in enumerate(mine) if s["do"] == "sum"), len(mine))
    names = {str(mine[late].get("label") or "") or next(iter(mine[late].get("columns") or []), "")} if late < len(mine) else set()
    rank = lambda i, s: 2.5 if s["do"] == "keep" and i > late and s.get("column") in names else _RANK[s["do"]]          # noqa: E731 - a condition on what was added up stands behind the sum
    ranked = [mine[i] for i in sorted(range(len(mine)), key=lambda i: (rank(i, mine[i]), i))]
    rest = [s for s in steps if s not in mine]
    source = next((i for i in reversed(range(len(rest))) if rest[i]["do"] == "read"), next((i for i in reversed(range(len(rest))) if rest[i]["do"] == "find"), -1))
    return [*rest[:source + 1], *ranked, *rest[source + 1:]]


def _sums(steps: list[dict], text: str, known: dict) -> list[dict]:
    """Two sums, one behind the other, never do what is meant: the second one adds up the first."""
    cells, sums = cells_of(known), [s for s in steps if s["do"] == "sum"]
    for s in sums:
        if s.get("how") == "count":          # it counts lines, whatever columns the model lists
            s["columns"] = []
    amounts = [h for h, (kind, _) in cells.items() if kind == "number" and table._QUANTITY.search(h) and not table._MONEY.search(h)]
    for s in sums:          # "how many did each branch sell?" asks for pieces, not for lines
        if s.get("how") == "count" and len(amounts) == 1 and re.search(r"(?i)\bhow many\b(?! (?:sales|rows|lines|orders|times|invoices))[^.;?\n]*\b(?:sell|sold|buy|bought|used?|take|took|taken)\b", text):
            s |= {"how": "sum", "columns": amounts, "label": ""}
    if len(sums) == 2 and sums[0].get("by") == sums[1].get("by") and sum(s.get("how") == "count" for s in sums) == 1 and any(s["do"] == "save" for s in steps):          # total amount and number of sales
        counted = next(s for s in sums if s.get("how") == "count")
        next(s for s in sums if s is not counted)["count"] = bool(re.search(r"(?i)\b(?:number|count) of\b|\bcount\b|\bhow (?:many|often)\b(?! (?:is|are|was|were|did|do|does|of)\b)", text))
        steps = [s for s in steps if s is not counted]
    elif len(sums) > 1 and not any(s["do"] == "save" for s in steps) and any(re.search(r"\{(?:count|sum:)", str(s.get("text") or "")) for s in steps):          # "how many there are and what they come to": both stand in the notice, straight from the rows
        for s in (x for x in steps if x["do"] in ("note", "mail")):
            for o in sums:
                if o.get("how") == "sum" and o.get("label") and o.get("columns"):
                    s["text"] = str(s.get("text") or "").replace(f"{{sum:{o['label']}}}", f"{{sum:{o['columns'][0]}}}")
        steps = [s for s in steps if s not in sums]
    return steps


_FOOT = re.compile(r"(?i)\btotals?\b[^.;\n]{0,12}\b(?:at|on|along|under|below) (?:the |it|them)?(?:bottom|end|foot|last)?|\btotal (?:row|line)\b|\b(?:row|line) (?:with|of|for) (?:the |a )?totals?\b|\btotals? underneath\b|\bgrand total\b")


def _order_by(text: str, known: dict) -> tuple[str, str]:
    """sorted by supplier / the sales over £500, by date, ..."""
    cells = cells_of(known)
    days = [h for h, (kind, _) in cells.items() if kind == "date"]
    m = re.search(rf"(?i)\b(?:sort(?:ed|ing)?|order(?:ed)?|arranged?|rank(?:ed)?)\s+(?:\w+\s+){{0,4}}?by\s+(?:the\s+)?(?P<h>{_heads([h for h in cells if len(h) > 1]) or 'x^'})" + (rf"|(?:,|\band)\s*by\s+(?P<d>{_heads(days)})" if days else ""), without_names(text, known))
    said = (m["h"] or m["d"]) if m and days else m["h"] if m else ""
    return next((h for h in cells if h.casefold() == said.casefold()), ""), m[0].strip(" ,") if m else ""


def finish(steps: list[dict], text: str, known: dict) -> list[dict]:
    """The last look at a flow with tables: a sum that was passed over, what stands before and behind it, the columns, a letter that nobody writes."""
    steps = _sums(steps, text, known)
    asked, at = _per(text, known), next((i for i, s in enumerate(steps) if s["do"] in ("read", "keep", "dedupe")), None)
    total = next((s for s in steps if s["do"] == "sum"), None)
    days = {h for h, (kind, _) in cells_of(known).items() if kind == "date"}
    grouped = lambda heads: re.search(rf"(?i)\b(?:per|each|every|for each|for every)\s+(?:\w+\s+)?(?:{'|'.join(_heads([h]) for h in heads) or 'x^'})|(?<!sorted )(?<!ordered )(?<!sort )(?<!order )\bby\s+(?:\w+\s+)?(?:{'|'.join(_heads([h]) for h in heads if h not in days) or 'x^'})", without_names(text, known))          # noqa: E731
    key = {hs[0] for hs in known["heads"].values() if hs}          # the first column names the row itself: the number of the invoice
    if total and total.get("how") == "sum" and (len(total.get("by") or []) > 1 or set(total.get("by") or [""]) <= key) and _FOOT.search(text) and not grouped(total["by"]):          # "date, item and amount, and a total at the bottom": a list, no groups
        for s in (x for x in steps if x["do"] == "sort" and x.get("column") == total.get("label")):
            s["column"] = (total.get("columns") or [""])[0]
        for s in (x for x in steps if x["do"] == "save"):
            s["columns"] = [c for c in s.get("columns") or [] if c != total.get("label")]
        steps.remove(total)
        total = None
    if total and total.get("how") == "sum" and len(total.get("by") or []) > 2 and not grouped(total["by"]):          # the rows themselves, "added up" by all their columns
        for s in (x for x in steps if x["do"] in ("note", "mail") and total.get("label") and total.get("columns")):
            s["text"] = str(s.get("text") or "").replace(f"{{sum:{total['label']}}}", f"{{sum:{total['columns'][0]}}}")
        steps, total = [s for s in steps if s is not total], None
    if asked and total and total.get("how") == asked["how"] == "sum" and total.get("by") == asked["by"] and set(total.get("columns") or []) < set(asked["columns"]):          # "add up the quantity and the amount per item", and one of them was forgotten
        total["columns"] = asked["columns"]
        if m := re.search(rf"(?i)\b(?:highest|biggest|largest|most|lowest|smallest)\s+({_heads(asked['columns'])})\s+first\b", text):
            for s in (x for x in steps if x["do"] == "sort"):
                s["column"] = next(c for c in asked["columns"] if c.casefold() == m[1].casefold())
    if asked and at is not None and not total and not any(s.get("one_file_per") for s in steps):
        spot = next((i for i, s in enumerate(steps) if i > at and s["do"] not in ("read", "keep", "dedupe")), len(steps))
        total = asked | {"if": "always"}
        steps.insert(spot, total)
    for s in [s for s in steps if s["do"] == "zip"]:          # "save it, then zip that file": the new table goes in, not what it was made of
        before = steps[:steps.index(s)]
        made = next((o for o in reversed(before) if o["do"] in ("save", "find")), {})
        if made.get("do") == "save" and made.get("name") and re.search(r"(?i)\bzip (?:up )?(?:it|that|this|the (?:result|new|table|file|csv|spreadsheet|report))\b|\b(?:that|this|the result|the new) (?:file|table|csv|spreadsheet)?", str(s.get("q") or "")):
            folder, _, base = str(made["name"]).rpartition("/")
            steps.insert(steps.index(s), {"q": s["q"], "do": "find", "if": s.get("if", "always"), "folder": folder, "names": re.sub(r"\{\w+\}", "*", base) if re.search(r"\.\w{3,4}$", base) else f"{base}.*", "subfolders": False, "age": "any", "age_n": 0, "fixed": True})
    steps = [s for s in steps if not (s["do"] == "save" and re.search(r"(?i)\.(?:eml|txt)$", str(s.get("name") or "")))]          # a letter is no table
    if total:
        if len(total.get("columns") or []) > 1 or str(total.get("label") or "").casefold() not in text.casefold():          # one heading does not fit on two columns, and nobody has asked for this one
            for s in (x for x in steps if total.get("label") and x["do"] in ("sort", "keep") and x.get("column") == total["label"]):
                s["column"] = next(iter(total.get("columns") or []), s["column"])
            for s in (x for x in steps if total.get("label") and x["do"] in ("note", "mail")):
                s["text"] = str(s.get("text") or "").replace(f"{{sum:{total['label']}}}", f"{{sum:{next(iter(total.get('columns') or []), total['label'])}}}")
            total["label"] = ""
        groups = "|".join(_heads([h]) for h in total.get("by") or []) or "x^"
        if total.get("by") and not any(s["do"] == "save" for s in steps) and not re.search(rf"(?i)\b(?:per|by|each|every)\s+(?:\w+\s+)?(?:{groups})", text):          # "how much did they spend, all branches together?"
            total["by"] = []
            if total.get("how") == "count":          # a number without groups: the notice counts by itself
                steps = [s for s in steps if s is not total]
        for s in (x for x in steps if x["do"] == "sort"):
            heads = [*(total.get("by") or []), total.get("label") or next(iter(total.get("columns") or []), ""), *(total.get("columns") or [])[1:]]
            if s.get("column") in (total.get("by") or []) and total.get("how") != "count" and re.search(r"(?i)\b(?:highest|largest|biggest|lowest|smallest|dearest|best|worst)\b[^.;\n]{0,30}\bfirst\b|\b(?:highest|largest|biggest|best) (?:at the top|to (?:lowest|smallest))\b", text) and cells_of(known).get(s["column"], ("",))[0] == "word":          # "highest category first" goes by the sum
                s["column"] = ""
            if s.get("column") not in heads and total.get("how") != "count":
                s["column"] = heads[len(total.get("by") or [])]
    else:
        cells = cells_of(known)
        if not any(s["do"] == "sort" for s in steps) and any(s["do"] == "save" for s in steps) and (order := _order_by(text, known))[0]:
            column, words = order
            steps.append({"q": words, "do": "sort", "if": "always", "column": column, "order": "large_first" if re.search(r"(?i)\b(?:highest|largest|biggest|newest|latest|most \w+) first|descending|high(?:est)? to low", text) else "small_first", "top": 0})
        for s in (x for x in steps if x["do"] == "sort" and cells and x.get("column") not in cells):
            money = [h for h, (kind, _) in cells.items() if kind == "number" and table._MONEY.search(h)]
            s["column"] = table.closest(str(s.get("column") or ""), list(cells)) or (money[0] if len(money) == 1 else s.get("column"))
    if any(s["do"] == "sum" for s in steps) and all(s.get("one_file_per") for s in steps if s["do"] == "save") and any(s["do"] == "save" for s in steps) and not any(s["do"] in ("note", "mail", "check") for s in steps):          # the parts hold the rows, and nobody reads the sum
        steps = [s for s in steps if s["do"] != "sum"]
    for s in (x for x in steps if x["do"] == "dedupe" and x.get("columns")):          # the whole row counts, unless "the same customer" is said
        s["columns"] = [c for c in s["columns"] if re.search(rf"(?i)\b(?:same|identical|equal|(?:one|once|only one)(?: \w+)? (?:per|for each|for every))\s+(?:\w+\s+){{0,2}}?{_heads([str(c)])}", text)]
    for s in (x for x in steps if x["do"] == "save" and not x.get("one_file_per")):
        if (foot := _FOOT.search(text)) and not re.search(r"(?i)\b(?:without|no|not|minus|leave out|drop|remove|except)\b[^.;\n]{0,20}$", text[:foot.start()]) and not any(o["do"] == "sum" for o in steps):          # a list with a total below it
            s["total"] = True
    steps = in_order(steps)
    for way in ("yes", "no"):          # the same within one way of a fork
        spot = next((i for i, s in enumerate(steps) if s["do"] == "save" and s.get("if") == way), None)
        late = [s for s in steps[spot + 1:] if s["do"] in ("keep", "sort") and s.get("if") == way] if spot is not None else []
        steps = [*steps[:spot], *late, *(s for s in steps[spot:] if s not in late)] if late else steps
    source = {n.folder for f in steps if f["do"] == "find" for n in chosen(f, known["files"])}
    if len(source) == 1 and re.search(r"(?i)\b(?:same|its own) (?:folder|place)\b|\bnext to (?:it|them|the original)", text):
        for s in (x for x in steps if x["do"] == "save" and x.get("name") and "/" not in str(x["name"])):
            s["name"] = f"{next(iter(source))}/{s['name']}".strip("/")
    steps = after_the_sum(steps, text, known)
    to = _ADDRESS.search(text)
    letter = next((s for s in steps if s["do"] == "note" and re.search(r"(?i)\.eml$", str(s.get("file") or ""))), None)
    if letter:          # a notice in a mail file is a draft mail
        letter |= {"do": "mail", "to": "", "subject": "", "name": letter["file"], "attach": False}
    if to and len(_ADDRESS.findall(text)) == 1:
        for s in (x for x in steps if x["do"] == "mail" and not x.get("to")):
            s["to"] = to[0]
    steps = [s for s in steps if not (s["do"] == "note" and str(s.get("file") or "x.txt").rsplit("/", 1)[-1] not in text and any(o["do"] == "mail" and o.get("q") == s.get("q") for o in steps))]          # "a draft was written": nobody has asked for that
    if to and not any(s["do"] == "mail" for s in steps) and re.search(r"(?i)\b(?:draft|write|prepare|do|make)\b[^.;\n]{0,40}?\be-?mail\b|\be-?mail draft|\bdraft\b[^.;\n]{0,20}\bto\b", text) and not any(s["do"] == "check" for s in steps):
        clause = next((c.strip() for c in re.split(r"[.;\n]\s|,\s*(?=(?:otherwise|if not|if so|else|or else)\b)", text) if to[0] in c), to[0])
        steps.append({"q": clause, "do": "mail", "if": "always", "to": to[0], "subject": "", "text": "{table}" if any(s["do"] == "read" for s in steps) else "{list}" if any(s["do"] == "find" for s in steps) else "", "name": "", "attach": False})
    for s in (x for x in steps if x["do"] == "mail"):
        if s.get("to") and "@" not in str(s["to"]):          # "Owen" is no address: a person puts it in
            s["to"] = ""
        subject = re.search(rf"(?i)\bsubject(?: line)?(?:\s*(?:is|of|:|should be|saying|line))*\s*{QUOTE}([^“”\"\n]{{2,100}}?){QUOTE}", text)
        s["subject"] = subject[1] if subject else str(s.get("subject") or "") or str(next((o.get("name") for o in steps if o["do"] == "save"), "") or "").rsplit("/", 1)[-1].rsplit(".", 1)[0] or re.split(r"[:{\n]|\.\s", str(s.get("text") or ""))[0].strip()[:60] or "Draft"
        if re.match(r"(?i)draft (?:e-?)?mail|draft\b.*@", s["subject"]):          # what was asked for is no subject
            source = {n.stem for f in steps if f["do"] == "find" for n in chosen(f, known["files"])}
            s["subject"] = source.pop() if len(source) == 1 else "Draft"
        s["subject"] = re.sub(r"(?i)\s+(?:for|on|of|from|at|in|as of|dated|the)$", "", s["subject"])
    columns(steps, text, known)
    csv = re.search(r"(?i)\b(?:as|to|into|in) (?:an? )?csv\b|\bcsv (?:file|version|format|copy)\b|,\s*csv\b", without_names(text, known))
    for s in (x for x in steps if x["do"] == "save" and not x.get("one_file_per") and not re.search(r"(?i)\.(?:xlsx|csv)$", str(x.get("name") or ""))):
        name = str(s.get("name") or "").strip("/")
        source = [n for f in steps if f["do"] == "find" for n in chosen(f, known["files"])]
        if name and len(source) == 1 and (name in known["folders"] or "/" in name and re.search(rf"(?i)\b(?:in|into|to|under)\s+(?:the\s+)?(?:new\s+)?(?:folder\s+)?{QUOTE}?{re.escape(name)}{QUOTE}?(?!\s+(?:as|called)|\w|/)", text)):          # "convert the stock list to CSV and put it in Stock/Export"
            name = f"{name}/{source[0].stem}"
        s["name"] = name + (".csv" if csv else ".xlsx") if name else ""
    wishes = impossible(text)
    return [s for s in steps if not (s["do"] in ("rename", "note") and s.get("q") and any(str(s["q"]) in w or w in str(s["q"]) for w in wishes))]          # what cannot be done is said, and not done in some other way


# ---------------------------------------------------------------- which columns
def columns_in(text: str, heads: list[str]) -> list[str]:
    """"with just the Name and Overtime columns" -> both; [] when all are wanted or nothing was said."""
    if not heads:
        return []
    one = _heads(heads)
    each = rf"(?:(?:the|their|days?|hours?|(?:number|amount) of|what(?:['’]s| is)|how much is|how many(?: are| there are)?)\s+)*{QUOTE}?(?:{one})(?:s\b)?{QUOTE}?(?:\s+(?:names?|numbers?|no\.|dates?)\b)?"
    some = rf"{each}(?:\s*(?:,\s*and|,|and|&|/|plus|\+)\s*{each})*"
    back = {h.casefold(): h for h in heads}
    listed = lambda part: list(dict.fromkeys(back[x.casefold()] for x in re.findall(rf"(?i){one}", part)))          # noqa: E731
    for m in re.finditer(rf"(?i)\b(?:only|just|nothing but|simply)\b(?:\s+(?:keep|need|want|show|include|the|two|three|four|columns?|with|by|their|its|save|list|headings?|for)\b)*[:\s]+(?P<list>{some})(?P<word>\s+columns?)?(?P<next>[^.;\n]{{0,16}})|\b(?:columns?|headings?)[:\s]+(?P<list2>{some})(?:\s+only|\s*[.;\n]|\s*$)|(?P<list3>{some})\s+(?:columns?\s+)?(?:only\b|and nothing else|will do|is enough|are enough|columns?\b(?=[^.;\n]{{0,40}}\bonly\b))|(?:^|(?<=[.?!:;]\s)|(?<=\n))(?P<list6>{some})(?=\s*(?:[,.;\n]|$))|\bwith (?P<list5>{some})(?!\s*(?:,|and\b|&)+\s*(?:and\s+)?(?:the\s+)?(?:{one}))(?=\s*(?:,|as\b|in\b|into\b|to\b|\.|;|$|\n))|\b(?:show|showing|list|listing|include|including|containing|give|giving|i['’]d like|i want|i need)\b(?: me| us)?\s+(?P<list4>{some})(?!\s*(?:of|over|under|below|above|is|are)\b)", text):
        found = listed(m["list"] or m["list2"] or m["list3"] or m["list4"] or m["list5"] or m["list6"])
        if (m["list4"] or m["list5"] or m["list6"]) and len(found) < 2:
            continue
        if m["list"] and not m["word"] and (len(found) < 2 or re.match(rf"(?i)\s*(?:is|are|of|over|under|below|above|more|less|at least|{QUOTE}?\d)", m["next"] or "")):
            continue
        return found
    m = re.search(rf"(?i)\b(?:without|leave out|leaving out|drop|remove|not|minus|except|apart from|no need for) (?P<list>{some})\s+columns?\b|\b(?:leave out|leaving out|drop|no need for|minus|without the) (?P<list2>{some})(?=\s*(?:[.,;)]|$|please\b|and\b))", text)
    return [h for h in heads if h not in listed(m["list"] or m["list2"])] if m else []


def columns(steps: list[dict], text: str, known: dict) -> None:
    """Which columns a new table shows: as the request says, otherwise as the model has understood it, but only headings that are there."""
    heads = [h for hs in known["heads"].values() for h in hs]
    bare, numbers = without_names(text, known), [h for h, (kind, _) in cells_of(known).items() if kind == "number"]
    if len(numbers) == 1 and not re.search(rf"(?i){_heads(numbers)}", re.split(r"(?i)\bonly\b", bare)[-1]):          # "name and hours only", and the column is called Overtime
        bare = re.sub(r"(?i)\b(?:hours|days|amounts?|figures?)\b", numbers[0], bare)
    named = columns_in(bare, list(dict.fromkeys(heads)))
    saves = [s for s in steps if s["do"] == "save"]
    for s in saves:
        before = steps[:steps.index(s)]
        if any(o["do"] == "sum" for o in before) and not s.get("one_file_per"):          # what a sum leaves is short enough, and its headings are not known yet
            s["columns"] = []
            continue
        listed = [h for h in dict.fromkeys(heads) if re.search(rf"(?i){_heads([h])}", text)]
        mine = [] if not set(s.get("columns") or []) <= {*listed, *(c for c in s.get("columns") or [] if str(c).casefold() in text.casefold())} else [next((h for h in heads if table.same(h) == table.same(str(c))), None) or table.closest(str(c), list(dict.fromkeys(heads))) for c in s.get("columns") or []]
        s["columns"] = (named if len(saves) == 1 else []) or list(dict.fromkeys(c for c in mine if c))
        if set(s["columns"]) >= set(heads):
            s["columns"] = []


# ---------------------------------------------------------------- the fork
_IF = r"\b(?:if|when|should|in\ case|as\ long\ as|provided)\b"
_IS = _OP.replace(" ", r"\ ")          # for a pattern in which blanks do not count
_THINGS = r"(?:files?|pdfs?|scans?|reports?|invoices?|quotes?|rows?|lines?|entries|items?|names?|people|of (?:them|those)|ones?|\w+s)"
_MANY = re.compile(rf"""(?ix)
    (?P<sold>{_IF}[^.;\n?]{{0,50}}?\b(?:sold|sells|sell|spent|made|took|earned|ordered|bought|owes?|owed|invoiced)\s+(?:us\s+)?{_IS.replace('P<', 'P<s')}\s+(?P<sv>£\s?{_D}))
  | (?P<total>{_IF}[^.;\n?]{{0,60}}?\b(?:total|sum|adds?\ up|comes?|amounts?)\b[^.;\n?]{{0,24}}?\s(?:{_IS}\s+(?P<tv>{_N})|(?P<tv2>{_N})\s*(?:(?P<tup>or\ (?:more|over|above)|and\ up)|or\ (?:less|under|below))))
  | (?P<more_than>{_IF}[^.;\n?]{{0,40}}?\b(?:there\ (?:are|is|were)|there['’]?s|there['’]?re|we\ have|i\ have|it\ has|holds?|contains?|got|find|see|gets?\ to|(?:are|is))\s+(?:still\s+|only\s+)?{_IS.replace('P<', 'P<c')}\s+(?P<cv>\d+|{_WORD})\b(?!\s*(?:days?|weeks?|months?|years?|hours?|pounds|mb)\b))
  | (?P<who>{_IF}\s+{_IS.replace('P<', 'P<w')}\s+(?P<wv>\d+|{_WORD})\s+(?:of\s+(?:them|the|our)\s*)?(?:\w+\s+)?{_THINGS}\b)
  | (?P<bare>{_IF}\s+(?:(?:it|that|there)\s*(?:['’]s|is|are|was|were)\s+)?{_IS.replace('P<', 'P<b')}\s+(?P<bv>\d+|{_WORD})\b(?=\s*(?:[,.;:]|then\b|$)))
  | (?P<or_more>{_IF}[^.;\n?]{{0,60}}?\b(?P<ov>\d+|{_WORD})\s+(?:{_THINGS}\s+)?(?:(?P<up>or\ (?:more|over|higher|greater|above)|and\ (?:up|over|more))|(?P<down>or\ (?:fewer|less|under|lower|below)))\b)
  | (?P<should>\b(?:check|make\ sure|see|verify|confirm|there\ (?:should|must|ought\ to)\ be|should\ (?:be|have|hold|contain))\b[^.;\n]{{0,60}}?\b(?:at\ least\s+(?P<sn>\d+|{_WORD})|(?P<sn2>\d+|{_WORD})\s+(?:\w+\s+){{0,2}}(?:or\ more|and\ up))\b)
  | (?P<short>{_IF}\s+[^.;,\n?]{{0,40}}?\b(?:missing|not\ enough|too\ few|incomplete|not\ all\ there)\b)
  | (?P<none>{_IF}\s+(?:there\s+(?:is|are|was|were)\s+(?:no\b|none|nothing|not\ any)|there\s+(?:is|are)n['’]?t\s+any|there['’]?s\s+(?:no\b|none|nothing)|nothing|nobody|no\ one|none|no\ \w+)|{_IF}[^.;,\n?]{{1,40}}?\b(?:is|are)\s+(?:empty|zero|none)\b)
  | (?P<any>{_IF}\s+(?:there\s+(?:is|are|was|were|be)\s+(?:any|some|something|anything|one|at\ least\ (?:one|1)|(?:new\s+)?(?!no\b|not\b|none\b|more\b|fewer\b|less\b|over\b|under\b|only\b|enough\b|exactly\b|\d)[a-z]+s\b)|there['’]?s\s+(?:any|some|something|anything|one)|(?:any|some)(?:thing|body|one)?\b|you\s+(?:find|see)\s+(?:any|some)|i\s+have\s+any|(?:one|1)\ or\ more))
  | (?P<so>\bif\s+(?:so|yes)\b|\bif\s+(?:we|you|they|it|there|he|she)\s+(?:did|have|has|was|were)\b(?=\s*[,:])|\bif\s+(?:they|it|there)\s+(?:is|are|does|do)\b(?=\s*[,:]))
  | (?P<other>\botherwise\b|\bif\s+there\s+(?:are|is)(?:\s+not|n['’]?t)\s+(?:\d+|enough|that\ many)\b|\bif\s+not\b|\bif\s+(?:it|they|that)\s+(?:is|are|was|were|comes?\ to)\s+(?:less|fewer|lower|under|below|not)\b(?!\s+than)|\bif\s+(?:we|you|they|it|there|that)\s+(?:did|have|has|was|were)(?:\s+not|n['’]?t)\b|\bif\s+(?:they|it|that)(?:['’]?s|\s+(?:is|are|does|do))\s*(?:not|n['’]?t)\b|\bor\s+else\b|(?<=[.;,])\s*else\b)""")


def questions(text: str) -> list[dict]:
    """"If there are more than 4 PDFs ... If there are 4 or fewer ..." -> {op, n, at, end} for each; op "else" is the other way of the one before."""
    out = []
    bare = text
    for at, said in quoted(text):          # "Not enough scans yet" is an answer and no question
        bare = bare[:at + 1] + "\ue000" * len(said) + bare[at + 1 + len(said):]
    for m in _MANY.finditer(bare):
        g = m.groupdict()
        what, column = "", ""
        if g["total"]:
            what, n = "total", float(number(g["tv"] or g["tv2"]))
            op, n = (">=" if g["tup"] else "<=", n) if g["tv2"] else (">=", n) if g["ge"] else ("<=", n) if g["le"] else ("<=", n - .01) if g["lt"] else (">=", n + .01)
        elif g["sold"]:
            what, n = "total", float(number(g["sv"]))
            op, n = (">=", n) if g["sge"] else ("<=", n) if g["sle"] else ("<=", n - .01) if g["slt"] else (">=", n + .01)
        elif g["who"]:
            n = int(float(number(g["wv"])))
            op, n = (">=", n) if g["wge"] else ("<=", n) if g["wle"] else ("<=", n - 1) if g["wlt"] else (">=", n + 1)
        elif g["bare"]:
            n = int(float(number(g["bv"])))
            op, n = (">=", n) if g["bge"] else ("<=", n) if g["ble"] else ("<=", n - 1) if g["blt"] else (">=", n + 1)
        elif g["more_than"]:
            n = int(float(number(g["cv"])))
            op, n = (">=", n) if g["cge"] else ("<=", n) if g["cle"] else ("<=", n - 1) if g["clt"] else (">=", n + 1)
        elif g["or_more"]:
            op, n = ">=" if g["up"] else "<=", int(float(number(g["ov"])))
        elif g["should"]:          # "check that there are at least 3": the question, without an "if"
            op, n = ">=", int(float(number(g["sn"] or g["sn2"])))
        elif g["so"]:
            op, n = (out[0]["op"], out[0]["n"]) if out else (">=", 1)
        else:
            op, n = ("else", 0) if g["other"] or g["short"] and out else ("<=", 0) if g["none"] or g["short"] else (">=", 1)
        out.append({"op": op, "n": round(n, 2) if n != int(n) else int(n), "what": what, "column": column, "q": text[m.start():m.end()].strip(), "at": m.start(), "end": m.end()})
    return out


def fork(steps: list[dict], text: str, known: dict) -> list[dict]:
    """What stands behind a question is its answer. The way of each step is read off the place of its words, not taken from the model."""
    asked = questions(text)
    if not asked or asked[0]["op"] == "else":
        return steps
    for q in asked:          # "warn me if not", "tell me if there are fewer than 3": the answer stands in front of its question
        clause = re.split(r"[.;\n]|,\s|\band\b|\bbut\b", text[:q["at"]])[-1]
        if re.match(r"(?i)\s*(?:please |then |just |also )*(?:tell|warn|let|remind|notify|alert|flag|shout|give|leave|write|draft|move|copy|zip|delete|send|say)\b", clause) and re.match(r"\W*(?:$|[.;,\n]|and\b|or\b|(?:\w+\W+){0,8}?(?:[.;\n]|$))", text[q["end"]:]):
            q["at"] -= len(clause) - (len(clause) - len(clause.lstrip()))
    first, ends = asked[0], [m.end() for m in re.finditer(r"[.!?](?=\s|$)|\n", text)] + [len(text)]
    same = lambda q: q["op"] == first["op"] and q["n"] == first["n"]          # noqa: E731
    pieces = []
    for i, q in enumerate(asked):
        stop = min([e for e in ends if e > q["end"]] + [len(text)])
        pieces.append((q["at"], min(stop, asked[i + 1]["at"]) if i + 1 < len(asked) else stop, "yes" if same(q) else "no"))

    def way(s: dict) -> str | None:
        quote = str(s.get("q") or "")
        at = text.find(quote) if quote else -1
        if at < 0:
            return None
        end = at + len(quote) - 1          # the model likes to quote the question together with the answer: the last words count
        return next((w for a, b, w in pieces if a <= end < b), "always" if end < first["at"] or re.search(r"(?i)\b(?:either way|in any case|in both cases|whatever|regardless|anyway|always)\b", text[ends_before(at):end]) else None)

    def ends_before(at: int) -> int:
        return max([0] + [e for e in ends if e <= at])
    acts = [s for s in steps if s["do"] in ("move", "copy", "zip", "trash", "rename", "note", "mail", "save")]
    ways, model = {id(s): way(s) for s in acts}, {id(s): s.get("if") for s in acts}
    if not any(w in ("yes", "no") for w in ways.values()):
        return steps
    check = next((s for s in steps if s["do"] == "check"), None) or {"q": first["q"], "do": "check"}
    sure = [(s.get("if"), ways[id(s)]) for s in acts if ways[id(s)] in ("yes", "no") and s.get("if") in ("yes", "no")]
    turned = sum(a != b for a, b in sure) > sum(a == b for a, b in sure)          # the model asked the opposite question: its other answers are turned round too
    for s in acts:
        s["if"] = ways[id(s)] or ({"yes": "no", "no": "yes"}.get(s.get("if"), "always") if turned else s.get("if", "always"))
    rest = [s for s in steps if s["do"] != "check"]
    told: dict[str, dict] = {}
    for s in [s for s in rest if s["do"] == "note" and ways.get(id(s)) in ("yes", "no")]:          # one sentence of the request, and a notice for both ways: only one of them was asked for
        other = told.setdefault(f"{s.get('q')}|{s['if']}", s)
        if other is not s:
            rest.remove(other if model.get(id(other)) != ways[id(s)] else s)
    spot = next(i for i, s in enumerate(rest) if s.get("if") in ("yes", "no"))
    table_there = any(s["do"] in ("read", "keep", "dedupe", "sort", "sum") for s in rest[:spot])
    added = next((s for s in rest[:spot] if s["do"] == "sum" and s.get("columns")), None)
    column = "" if first["what"] != "total" else str(added.get("label") or added["columns"][0]) if added else next((h for h, (kind, _) in cells_of(known).items() if kind == "number" and table._MONEY.search(h)), str(check.get("column") or ""))
    what = "total" if first["what"] == "total" and table_there and column else "rows" if table_there else "files"
    check |= {"if": "always", "what": what, "column": column, "op": first["op"], "n": first["n"]}
    return [*rest[:spot], check, *rest[spot:]]


def letters(steps: list[dict], text: str, known: dict) -> list[dict]:
    """A letter about rows shows the rows; and only what is there can be added up in a text."""
    for s in (x for x in steps if x["do"] == "check" and x.get("what") == "rows"):          # rows can only be counted in a table
        if not any(o["do"] in ("read", *_RANK) for o in steps[:steps.index(s)]):
            s["what"] = "files"
    for s in (x for x in steps if x["do"] == "note" and "{list}" in str(x.get("text") or "")):          # behind a table that was worked on, the rows are meant
        if any(o["do"] in ("keep", "sort", "sum") for o in steps[:steps.index(s)]):
            s["text"] = str(s["text"]).replace("{list}", "{table}")
    for s in (x for x in steps if x["do"] in ("note", "mail")):
        above = steps[:steps.index(s)]
        if not any(o["do"] in ("read", "keep", "sort", "sum") for o in above):
            continue
        said = str(s.get("text") or "")
        if s["do"] == "mail" and re.match(r"(?i)(?:a )?draft (?:an? )?(?:e-?)?mail", said) and said not in text:          # the order, and no letter
            said = "{table}"
        if s["do"] == "mail" and "{table}" not in said:          # the names of files are nothing that somebody else can use
            own = any(w.casefold() == said.strip().casefold() for _, w in quoted(text))
            said = said.replace("{list}", "{table}") if "{list}" in said else said if own or "{sum:" in said else f"{said.strip()}\n\n{{table}}".strip()
        total = next((o for o in reversed(above) if o["do"] == "sum"), None)
        made = [h for h, (kind, _) in cells_of(known).items() if kind in ("number", "")]
        if total and total.get("by"):          # "{sum:Amount} per branch" would call the grand total so
            said = re.sub(r"\{sum:[^{}]+\}\s+(?:per|for each|by|for every)\s+\w+[.:]?", "", said)
        if total and total.get("how") != "count":          # behind a sum there are only its own columns
            first, *more = total.get("columns") or [""]
            said = said.replace(f"{{sum:{first}}}", f"{{sum:{total.get('label') or first}}}")
            made = [total.get("label") or first, *more]
        s["text"] = re.sub(r"\{sum:([^{}]+)\}", lambda m: m[0] if m[1] in made else f"{{sum:{near}}}" if (near := table.closest(m[1], made) or (made[0] if len(made) == 1 else "")) else "", said).strip()          # noqa: B023 - used at once
    return steps


_PART = re.compile(r"(?i)\b(?:one|an?|separate|its own|their own|own|individual|single)\s+(?:\w+\s+){0,2}?(?P<kind>files?|spreadsheets?|workbooks?|csvs?|excels?|sheets?)\b(?:\s+(?:file|each))?[^.;\n]{0,16}?\s(?:per|for each|for every|by|each)\s+(?:single )?(?P<per>[A-Za-z ]{3,30})|\bsplit\b[^.;\n]{0,60}?\b(?:by|per|for each|into)\s+(?P<per2>[A-Za-z ]{3,30})")


def _place(text: str, known: dict) -> str:
    """"They go in Reports/Customers": the folder that something is put into."""
    paths = [m[1].rstrip("/ .") for m in re.finditer(rf"(?i)\b(?:in|into|to|under|inside)\s+(?:the |a |our )?(?:new )?(?:folder )?(?:called |named )?{QUOTE}?([A-Z][\w&-]*(?: [\w&-]+)?/[\w& /-]*[\w&-])", text)]
    there = [f for f in sorted(known["folders"], key=len, reverse=True) if re.search(rf"(?:in|into|to|under)\s+(?:the |our )?{QUOTE}?{re.escape(f)}{QUOTE}?(?: folder)?\s*(?:[.,;)]|$|please|with|and|as|called|named)", text)]
    named = re.search(rf"(?i)\bfolder (?:called|named) {QUOTE}?([A-Z][\w& -]{{2,40}}?){QUOTE}?(?:[.,;)]|$| (?:in|on|at|with|and)\b)", text)
    return paths[-1] if paths else named[1] if named else there[0] if there else ""


def parts(steps: list[dict], text: str, known: dict) -> list[dict]:
    """"one Excel file per customer, in Reports/Customers", and the draft makes one file or none at all."""
    m = _PART.search(without_names(text, known))
    said = (m["per"] or m["per2"] or "") if m else ""
    head = next((h for h in sorted(cells_of(known), key=len, reverse=True) if re.match(rf"(?i)\s*{re.escape(h)}(?:s|es)?\b", said)), "")
    if not head or not any(s["do"] == "find" for s in steps):
        return steps
    split = next((s for s in steps if s["do"] == "save" and s.get("one_file_per")), None)
    if not split:
        split = next((s for s in steps if s["do"] == "save"), None)
        if split is None or any(s["do"] == "sum" for s in steps):
            split = {"q": m[0].strip(), "do": "save", "if": "always", "name": "", "one_file_per": head}
            steps.append(split)
        split["one_file_per"] = head
    ending = ".csv" if re.search(r"(?i)\bcsvs?\b", without_names(text, known)) and not re.search(r"(?i)\bexcel|\bxlsx", without_names(text, known)) or str(split.get("name")).endswith(".csv") else ".xlsx"
    if "{value}" not in str(split.get("name") or ""):
        place = _place(text, known) or str(split.get("name") or "").rpartition("/")[0]
        split["name"] = f"{place}/{{value}}{ending}".lstrip("/")
    return steps


# ---------------------------------------------------------------- words for the person
_ADDRESS = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
_SAID = re.compile(r"[“\"]([^“”\"\n]{2,300})[”\"]|(?<![\w])[‘']([^‘’'\n]{4,300})[’'](?!\w)")


def quoted(text: str) -> list[tuple[int, str]]:
    return [(m.start(), m[1] or m[2]) for m in _SAID.finditer(text)]


def notes(steps: list[dict], text: str, known: dict) -> list[dict]:
    """A text file with a sentence that the request gives and that no step writes; and the number or the total that somebody asked to be told."""
    there = {n.base for n in known["files"]}
    for at, name in file_names(text, there):
        if not re.search(r"(?i)\.(?:txt|eml)$", name) or name.rsplit("/", 1)[-1] in there or any(str(s.get("file") or s.get("name") or "").rsplit("/", 1)[-1] == name.rsplit("/", 1)[-1] for s in steps):
            continue
        words = next((w for spot, w in quoted(text) if spot > at + len(name) and not w.endswith(name)), "")
        bare = next((s for s in steps if s["do"] == "note" and not s.get("file") and words and words[:20] in str(s.get("text"))), None)
        if bare:
            bare["file"] = name
        elif words and not any(s["do"] in ("check", "mail") for s in steps):
            steps.append({"q": name, "do": "note", "if": "always", "text": words, "file": name})
    wish = re.search(r"(?i)\b(?:tell|let) me (?:know )?(?P<what>how many[^.;,\n]*|(?:what )?the (?:grand |overall )?total[^.;,\n]*|how much[^.;,\n]*|when [^.;,\n]*(?:done|finished|ready|there)\b)", text)
    for m in re.finditer(rf"(?i)\b(?:say|tell me|write|note(?: saying)?|message(?: saying)?|saying)[\s:]+{QUOTE}(?P<w>[^“”\"\n]{{3,200}}?){QUOTE}", text):          # the words for the other way, and no step says them
        if steps and not any(m["w"].strip(" .").casefold() in f"{s.get('text') or ''}\n{s.get('q') or ''}".casefold() for s in steps if s["do"] in ("note", "mail")) and not any(s["do"] == "mail" for s in steps):
            steps.append({"q": m[0], "do": "note", "if": "always", "text": m["w"], "file": ""})
    asked = re.search(r"(?i)\b(?P<what>how (?:much|many)\b[^?.\n]*)\?", text) if not wish and re.search(r"(?i)\b(?:tell|let) me\b", text) else None
    wish = wish or asked
    if wish and steps and not any(s["do"] == "note" and (str(s.get("q") or "") in wish[0] or wish[0] in str(s.get("q") or "") or re.search(r"\{(?:count|sum)", str(s.get("text") or ""))) for s in steps):          # asked for, and no step tells it
        steps.append({"q": wish[0], "do": "note", "if": "always", "text": f"{wish['what'][0].upper()}{wish['what'][1:]}:" if not wish["what"].lower().startswith("when") else "Done.", "file": ""})
    for s in (x for x in steps if x["do"] == "note"):
        asked, said = str(s.get("q") or ""), str(s.get("text") or "")
        if re.search(r"(?i)\b(?:which|what) (?:files|ones|scans|reports|invoices|pdfs|contracts)\b|\blist (?:of )?(?:the|all|them)\b|\b(?:their|the) names\b", text) and not re.search(r"\{(?:list|table)\}", said) and not any(o["do"] in ("read", "save", "mail") for o in steps) and s.get("if", "always") != "no":
            said = s["text"] = f"{said.rstrip()}\n{{list}}".strip()
        if re.search(r"(?i)\bhow many|\bthe (?:number|count)\b", asked) and not re.search(r"\{(?:count|sum)|\d", said):
            s["text"] = f"{said.rstrip()} {{count}}".strip()
        elif re.search(r"(?i)\btotals?\b|\bhow much\b|\bthe (?:figure|sum|amount)\b", asked) and s.get("if", "always") != "no" and not re.search(r"\d", said) and "{sum:" not in said and any(o["do"] == "read" for o in steps):
            money = [h for h, (kind, _) in cells_of(known).items() if kind == "number" and table._MONEY.search(h)]
            if len(money) == 1:
                s["text"] = f"{said.replace('{count}', '').rstrip()} {{sum:{money[0]}}}".strip()
    return steps


# ---------------------------------------------------------------- what this program cannot do
_CANNOT = [re.compile(p.replace("§", C)) for p in (          # § = the rest of the clause
    r"(?i:\b(?:send|forward|cc)\b(?! (?:me|us) (?:a |the |an )?(?:note|notice|reminder|heads|count|number|total|warning)))§",
    r"(?<![Aa]n )(?<![Tt]he )(?<![Dd]raft )(?<![Tt]his )(?<![Tt]hat )(?<![Aa] )(?<!order )\b[Ee]-?mail(?:ed)? (?:it|them|that|this|the|me|him|her|us|everyone|everybody|a copy|copies|round|out|[A-Z][a-z]+|[\w.+-]+@)§",
    r"(?:[^.;,\n]|\.(?=\w))*?(?:(?i:\b(?:slack|whats ?app|sms|skype|zoom)\b)|\bTeams\b|(?i:\b(?:on|in|via|to|over|a) teams\b|\bteams (?:message|channel|chat)|\btext (?:me|him|her|them|us)\b))§",
    r"(?i)\bprint(?:ed|ing|s)?(?: (?:it|them|the|that|this|out|off|a|two|three|copies)\b§|\b(?=\s*(?:[.;,\n]|$)))",
    r"(?i)§\b(?:upload|download|share ?point|dropbox|google drive|onedrive|icloud|the cloud|web ?site|web ?page|intranet|log ?in to|log into|fax)\b§",
    r"(?i)§\b(?:permanently|for good|for ever|forever|irreversibly|shred|(?:can(?:no|['’])?t|never) be (?:brought back|recovered|restored|undone|got back)|empty the (?:recycle )?bin)\b§",
    r"(?i)§\b(?:password[- ]protect\w*|encrypt\w*|put a password on)\b§",
    r"(?i)\b(?:open|start|launch|run) (?:it |them |that |the \w+ |up )?(?:in |the )?(?:excel|word|outlook|sage|xero|quickbooks|macro|script|program)\b§",
    r"(?i)\b(?:read|pull|extract|grab|get|take|copy|look up|pick up|note|list|add up|find)\b[^.;\n]{0,50}\b(?:amounts?|totals?|text|figures?|numbers?|address(?:es)?|dates?|what (?:it|they) says?|contents?)\b[^.;\n]{0,24}\b(?:from|inside|out of|off|in|of|on) (?:the |each |every |those |all )?(?:\w+ ){0,2}(?:pdfs?|scans?|pictures?|photos?|scanned \w+|leaflet)\b§",
    r"(?i)\b(?:convert|turn|change|save)\b[^.;,\n]{0,40}\b(?:in)?to (?:an? )?(?:pdf|word|jpe?g|picture|powerpoint)s?\b§",
    r"(?i)\b(?:ring|phone|pay|book|translate|reorder) (?:me|him|her|them|it|us|the|a|an|our|these|those)\b§",
    r"(?i)(?:^|(?<=\band )|(?<=\bthen )|(?<=\bplease ))order (?:it|them|the|more|some)\b(?!§\bby\b)§",
    r"(?i)§\b(?:by|via|over) (?:e-?mail|post|phone|text message)\b§", r"(?i)\b(?:have|get) (?:it|them|this|these) printed\b§",
    r"(?i)§\b(?:smaller than|under|less than|below) \d+(?:\.\d+)? ?(?:mb|kb|gb|meg\w*)\b§|§\b\d+(?:\.\d+)? ?kb\b§",
    r"(?i)§\b(?:\d+(?:\.\d+)? ?(?:%|per ?cent) (?:on top|more|extra|off|less|higher|lower|discount|added)|(?:increase|raise|reduce|lower|cut|put up|multiply) (?:the |all |every |each |our )?(?:\w+ )?(?:prices?|amounts?|figures?|costs?)|(?:add|including|plus|minus|work out|calculate) (?:the )?vat)\b§",
    r"(?i)§\bfolders? (?:by|per|for each|for every|named after the) (?:supplier|customer|company|sender|person|client|project|name)s?\b§",
    r"(?i)\b(?:remove|delete|drop|add|insert|rename) (?:the |an? )?(?:\w+ )?(?:columns?|headings?) (?:from|in|to|into) (?:the )?[^.;,\n]*\.(?:xlsx|csv)\b",
    r"(?i)\blook up\b[^.;\n]*\b(?:in|from) (?:the |our )?(?:\w+ ){0,3}(?:list|table|file|sheet|spreadsheet)\b",
    r"(?i)§\b(?:match(?:ed|ing)? (?:it |them |that |these )?(?:up )?(?:against|to|with)|v-?look-?up|cross[- ]?check\w*|look (?:it|them) up in|compare (?:it|them|this|that|the \w+) (?:with|to|against)|against the (?:\w+ ){1,3}(?:list|table|file))\b§",
    r"(?i)\b(?:put|add|get|pull|fill in|copy|bring)\b[^.;\n]*\bfrom (?:the|our)\b[^.;\n]*\b(?:next to|beside|alongside|against|in the same row|in(?:to)? (?:each|every) (?:row|line))\b§",
    r"(?i)§\b(?:printed|written|shown|stamped|stands?|says?) (?:on|in|inside) (?:the|each|it|them|every)\b§",
    r"(?i)§\b(?:on|in|into|to) (?:the |my |our |\w+['’]s )?(?:notice ?board|calendar|group chat|diary)\b§")]
_FINE = re.compile(r"(?i)\bi(?:['’]| wi)ll\b|\bi can\b|\bfor me to\b|\bmyself\b|\bready to\b|(?:don['’]?t|do not|never|without|no need to|not|before (?:i|we|it)|so (?:that )?i|what i|to) (?:be )?(?:send|e-?mail|forward|print|sent|sending)")


_PATH = re.compile(r"[\w&-]+(?:/[\w&-]+(?: (?!(?:and|then|or|but|please|with|to|in|so|as|for|when|if|on|at|by|from|before|after|is|are|was|were|has|have|that|which|of|every|each|once)\b)[a-z&][\w&-]*){0,3})+")


_CANNOT.append(re.compile(r"(?i)\b(?:which|what|who(?:se)?)\b[^.;?\n]*\b(?:is|are) missing\b"))


def impossible(text: str) -> list[str]:
    """The pieces of the request that no step can do."""
    out: list[str] = []
    paths = _PATH.findall(text)          # "Marketing/For print" is a folder and prints nothing
    text = _PATH.sub(lambda m: f"\ue000{paths.index(m[0])}\ue001", text)
    for pattern in _CANNOT:
        for m in pattern.finditer(text):
            before = re.split(r"[.;,\n]", text[:m.start()])[-1]
            if _FINE.search(before[-24:] + " ".join(m[0].split()[:3])):
                continue
            piece = re.sub(r"(?i)^(?:(?:and|then|but|also|please)\b|[,\s])+", "", m[0]).strip()
            piece = next((x for x in re.split(r"(?i),?\s+and\s+", piece) if pattern.search(x)), piece)
            piece = (piece.split("(")[0] if piece.count("(") > piece.count(")") else piece).strip()[:120]
            piece = re.sub("\ue000(\\d+)\ue001?", lambda x: paths[int(x[1])], piece)
            if piece and not any(piece in o or o in piece for o in out):
                out.append(piece)
    return out
