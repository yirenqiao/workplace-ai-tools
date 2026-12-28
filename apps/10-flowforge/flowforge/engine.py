"""Works a flow out on the picture of a folder. Nothing on the disk changes here: the result is a list of deeds, and what every step saw."""
from __future__ import annotations

import datetime as dt
import fnmatch
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass, field
from decimal import ROUND_HALF_UP, Decimal
from email.message import EmailMessage
from email.policy import SMTP

from ai_core.errors import AIError

from . import flow as flows
from . import table, tokens, words
from .space import MAX_READ, Node, Overlay, Space, clean, key


@dataclass
class Bundle:
    """What one step hands to the next."""
    files: list[Node] = field(default_factory=list)
    table: table.Table | None = None
    made: list[Node] = field(default_factory=list)
    idle: bool = False          # nothing arrived, so there was nothing to do
    checked: bool = False          # a check stands right before: what follows was wanted, even with nothing in hand
    told: list[Node] | None = None          # packed or cleared away: a notice behind it speaks of these files, not of the one zip or of nothing


@dataclass
class Result:
    state: str          # ready: there is something to agree to / nothing: nothing to do / error
    steps: dict[str, dict]
    deeds: list[dict]
    notes: list[dict]
    seen: int
    contents: dict[str, bytes]
    error: dict | None = None

    def digest(self) -> str:
        """The fingerprint of what a person agrees to: every deed, with size and time of each file it touches. For new files the contents
        count and not the number of bytes: an Excel file holds the time of its making, and is packed a byte longer or shorter each time."""
        return hashlib.sha256(json.dumps([[{k: v for k, v in d.items() if k != "bytes" or d["do"] != "write"} for d in self.deeds], self.notes], sort_keys=True, ensure_ascii=False).encode()).hexdigest()

    def public(self) -> dict:
        return {"state": self.state, "steps": self.steps, "deeds": self.deeds, "notes": self.notes, "seen": self.seen, "error": self.error, "digest": self.digest()}


def back(now: dt.datetime, n: int, unit: str) -> dt.datetime:
    """n days, weeks, months, years ago. Months by the calendar: one month before 31 March is 28 February."""
    if unit in ("day", "week"):
        return now - dt.timedelta(days=n * (7 if unit == "week" else 1))
    months = now.year * 12 + now.month - 1 - n * (12 if unit == "year" else 1)
    year, month = divmod(months, 12)
    if year < 1:
        return dt.datetime(1, 1, 1)
    last = (dt.date(year + (month == 11), (month + 1) % 12 + 1, 1) - dt.timedelta(days=1)).day
    return now.replace(year=year, month=month + 1, day=min(now.day, last))


ENDINGS = frozenset("pdf csv tsv xls xlsx xlsm doc docx ppt pptx txt rtf md odt ods jpg jpeg png gif bmp tif tiff heic svg psd dwg dxf zip eml msg log tmp bak mp3 mp4 wav mov xml json htm html".split())


def patterns(text: str, day: dict[str, str]) -> list[str]:
    """*.pdf; Invoice*; !*draft*  Several with ; or , between them, and with ! in front what is left out. A word without * is looked for
    anywhere in the name, an ending such as pdf or .pdf as an ending. A blank belongs to the name: "Stock list*" is one pattern."""
    out = []
    parts = [x for p in re.split(r"[;；,、]+", tokens.fill(text, day)) for x in (p.split() if re.fullmatch(r"\s*(?:!?\*?\.\w{1,5}\s+)+!?\*?\.\w{1,5}\s*", p) else [p])]
    for p in parts:
        p = unicodedata.normalize("NFC", p).strip()
        p, no = p.lstrip("!！ "), "!" if p[:1] in ("!", "！") else ""
        if not p:
            continue
        if "*" not in p and "?" not in p:
            p = f"*.{p.lstrip('.')}" if p.lstrip(".") in ENDINGS else p if re.search(r"\.[A-Za-z0-9]{1,5}$", p) else f"*{p}*"
        out.append(no + p)
    return out if any(p[0] != "!" for p in out) else ["*", *out]


def fits(name: str, wanted: list[str]) -> bool:
    has = lambda p: fnmatch.fnmatchcase(unicodedata.normalize("NFC", name).casefold(), p.casefold().replace("[", "[[]"))          # noqa: E731
    return any(has(p) for p in wanted if p[0] != "!") and not any(has(p[1:]) for p in wanted if p[0] == "!")


_ONE = re.compile(r"(\{count\} (?:(?!\w*s\b|(?:are|were|have|of|in|and)\b)[a-z]+ ){0,2})(people|(?:file|row|item|line|invoice|contract|report|scan|draft|quote|document|order|customer|product|duplicate|picture|PDF|sale|name|spreadsheet|table)(?=s\b))s?(?: (were|are|have)\b)?")


class Run:
    def __init__(self, flow: dict, space: Space, now: dt.datetime, lang: str = "en", mb: int = 1024 ** 2):
        self.flow, self.now, self.say, self.mb = flow, now, words.of(lang), mb
        self.paper = Overlay(space, now)
        self.day = tokens.of_day(now.date())
        self.notes: list[dict] = []
        self.seen = 0

    def work(self) -> Result:
        steps: dict[str, dict] = {s["id"]: {"state": "wait"} for s in self.flow["steps"]}
        issues = flows.problems(self.flow)
        if issues:
            i = issues[0]
            steps.get(i["step"], {}).update(state="error")
            return self._result("error", steps, {"code": f"flow.{i['code']}", "params": {k: v for k, v in i.items() if k not in ("code", "step")}, "step": i["step"], "fixes": []})
        out: dict[str, Bundle | None] = {}
        holds: dict[str, bool] = {}
        for s in flows.order(self.flow):
            sid, mine = s["id"], steps[s["id"]]
            open_ways = [a for a in s["after"] if out.get(a) is not None and (a not in holds or holds[a] == (s["when"] == "ok"))]
            if s["after"] and not open_ways:
                out[sid], mine["state"] = None, "skipped"
                continue
            got = self._gather([out[a] for a in open_ways])
            got.checked = got.checked or any(a in holds for a in open_ways)
            before = len(self.paper.deeds)
            try:
                b, about = getattr(self, f"_{s['do']}")(s, s["set"], got)
            except AIError as exc:
                mine["state"] = "error"
                return self._result("error", steps, {**exc.as_dict(), "step": sid, "fixes": fixes(s, exc)})
            if s["do"] == "check":
                holds[sid] = about["holds"]
            out[sid] = b
            mine.update(state="idle" if b.idle else "done", **about, deeds=len(self.paper.deeds) - before)
        return self._result("ready" if self.paper.deeds or self.notes else "nothing", steps)

    def _result(self, state: str, steps: dict, error: dict | None = None) -> Result:
        contents = {}
        for d in self.paper.deeds:
            if d["do"] == "write":
                contents[d["digest"]] = d.pop("_data")
        for d in self.paper.deeds:
            d.pop("_data", None)
        return Result(state, steps, self.paper.deeds if state != "error" else [], self.notes if state != "error" else [], self.seen, contents, error)

    @staticmethod
    def _gather(parts: list[Bundle]) -> Bundle:
        files, tables, made = {}, [], {}
        for p in parts:
            files |= {key(n.name): n for n in p.files}
            made |= {key(n.name): n for n in p.made}
            if p.table is not None and not any(p.table is t for t in tables):
                tables.append(p.table)
        joined = tables[0] if len(tables) == 1 else table.join([("", t) for t in tables], "fill") if tables else None
        return Bundle(list(files.values()), joined, list(made.values()), bool(parts) and all(p.idle for p in parts), any(p.checked for p in parts),
                      list({key(n.name): n for p in parts for n in (p.files if p.told is None else p.told)}.values()) if any(p.told is not None for p in parts) else None)

    # -- files ------------------------------------------------------------------------------------------------------
    def _find(self, s: dict, v: dict, got: Bundle):
        folder = clean(v["folder"], empty=True)
        if folder:
            place = self.paper.space.real(folder)
            if not place.is_dir() and not any(key(d.get("to", "")).startswith(key(folder) + "/") for d in self.paper.deeds) and not any(x["do"] in ("move", "copy") and key(x["set"]["to"].strip("/")) == key(folder) for x in self.flow["steps"]):          # on the first day the folder for the copies is not there yet
                have = self.paper.space.folders()
                raise AIError("folder_missing", name=folder, have=have[:12], best=table.closest(folder, have))
        wanted, all_files = patterns(v["names"], self.day), self.paper.scan(folder, v["deep"])
        self.seen += len(all_files)
        files = [n for n in all_files if fits(n.base, wanted)]
        named = len(files)
        limit = back(self.now, v["older"] or v["newer"] or 0, v["unit"]).timestamp() * 1e9
        if v["older"]:
            files = [n for n in files if n.mtime < limit]
        elif v["newer"]:
            files = [n for n in files if n.mtime >= limit]
        if v["bigger"]:
            files = [n for n in files if n.size > v["bigger"] * self.mb]
        return Bundle(files, got.table, got.made, not files, got.checked), {"n": len(files), "of": len(all_files), "named": named, "files": [n.name for n in files[:200]], "left": [n.name for n in all_files if n not in files][:50]}

    def _each(self, got: Bundle, change) -> tuple[Bundle, dict]:
        out, left = [], []
        for n, node in enumerate(got.files, 1):
            new = change(n, node)
            (left if new is node or new is None else out).append(new or node)
        return Bundle([*out, *left] if out or left else [], got.table, got.made, not got.files), {"n": len(out), "left": [n.name for n in left][:50]}

    def _base(self, name: str, n: int, node: Node) -> str:
        """A new name for a file. The ending belongs to the contents and stays."""
        base = tokens.fill(name, self.day | tokens.of_file(node.stem, node.suffix, node.day, n))
        if not base.casefold().endswith(node.suffix.casefold()):
            base += node.suffix
        if "/" in base or "\\" in base:
            raise AIError("bad_name", name=base[:80], better=re.sub(r"[/\\]", "_", base)[:80])
        return base

    def _into(self, v: dict, n: int, node: Node) -> str:
        folder = clean(tokens.fill(v["to"], self.day | tokens.of_file(node.stem, node.suffix, node.day, n)), empty=True)
        base = self._base(v["name"], n, node) if v["name"] else node.base
        return f"{folder}/{base}" if folder else base

    def _move(self, s: dict, v: dict, got: Bundle):
        return self._each(got, lambda n, node: self.paper.move(s["id"], node, self._into(v, n, node), v["clash"]))

    def _copy(self, s: dict, v: dict, got: Bundle):
        made: list[Node] = []

        def one(n, node):
            twin = self.paper.copy(s["id"], node, self._into(v, n, node), v["clash"])
            made.extend([twin] if twin else [])
            return twin
        b, about = self._each(got, one)
        return Bundle(got.files, got.table, [*got.made, *made], b.idle), about          # the originals go on, not the copies

    def _rename(self, s: dict, v: dict, got: Bundle):
        def one(n, node):
            base = self._base(v["name"], n, node)
            return self.paper.move(s["id"], node, f"{node.folder}/{base}" if node.folder else base, v["clash"])
        return self._each(got, one)

    def _zip(self, s: dict, v: dict, got: Bundle):
        if not got.files:
            return Bundle([], got.table, got.made, True), {"n": 0}
        name = tokens.fill(v["name"], self.day)
        made = self.paper.pack(s["id"], name if name.lower().endswith(".zip") else name + ".zip", got.files, v["clash"])
        if made and v["remove"]:
            for n in got.files:
                if key(n.name) != key(made.name):          # the old zip of the same name went in, the new one stays
                    self.paper.trash(s["id"], n)
        return Bundle([made] if made else [], got.table, [*got.made, *([made] if made else [])], told=got.files), {"n": len(got.files), "made": made.name if made else ""}

    def _trash(self, s: dict, v: dict, got: Bundle):
        for n in got.files:
            self.paper.trash(s["id"], n)
        return Bundle([], got.table, got.made, not got.files, told=got.files), {"n": len(got.files)}

    # -- tables -----------------------------------------------------------------------------------------------------
    def _read(self, s: dict, v: dict, got: Bundle):
        if not got.files:
            return Bundle([], None, got.made, True), {"n": 0}
        names = {key(n.name) for n in got.files}
        tables = []
        for n in got.files:
            lock = f"~${n.base[2:]}" if len(n.stem) > 7 else f"~${n.base}"          # how Office marks a file that is open; long names lose two letters
            if n.suffix.lower().startswith(".xls") and n.real and any((n.real.parent / x).exists() for x in (lock, f"~${n.base}")) and key(n.name) in names:
                raise AIError("file_open", name=n.name)
            tables.append((n.name, table.read(n.name, self.paper.read(n))))
        if v["mark"]:
            for name, t in tables:
                t.heads.append(self.say("data.file"))
                for r in t.rows:
                    r.append(name.rsplit("/", 1)[-1])
        t = table.join(tables, v["gaps"])
        return Bundle(got.files, t, got.made, not t.rows), {"n": len(got.files), "rows": len(t.rows), "table": t.sample(), "notes": t.notes[:5]}

    def _shown(self, got: Bundle, t: table.Table, before: int) -> tuple[Bundle, dict]:
        return Bundle(got.files, t, got.made, not t.rows), {"n": len(t.rows), "of": before, "table": t.sample()}

    def _keep(self, s: dict, v: dict, got: Bundle):
        t = got.table
        if t is None:
            return Bundle(got.files, None, got.made, True), {"n": 0}
        at, op = t.at(v["column"]), v["op"]
        value = tokens.fill(v["value"], self.day)
        m = re.fullmatch(r"\[(.+)\]", value.strip())
        other = t.at(m[1]) if m else None          # [Reorder level]: compare with another column of the same row
        picks, several = [], [x.strip() for x in value.split(";") if x.strip()] if other is None and op in ("=", "!=", "contains", "not_contains") and ";" in value else []          # "IT; HR": one of them, or none of them
        for i, r in enumerate(t.rows):
            try:
                ok = (any if op in ("=", "contains") else all)(_holds(r[at], op, x) for x in several) if several else _holds(r[at], op, r[other] if other is not None else value)
            except ValueError as exc:
                raise AIError("not_a_number", column=v["column"], value=str(exc)[:40], place=t.where[i] if t.where else "") from exc
            if ok:
                picks.append(i)
        return self._shown(got, t.with_rows(picks), len(t.rows))

    def _dedupe(self, s: dict, v: dict, got: Bundle):
        t = got.table
        if t is None:
            return Bundle(got.files, None, got.made, True), {"n": 0}
        at, seen, picks = [t.at(c) for c in v["columns"]] or list(range(len(t.heads))), set(), []
        for i, r in enumerate(t.rows):
            k = tuple(unicodedata.normalize("NFKC", table.plain(r[a])).casefold() for a in at)
            if k not in seen:
                seen.add(k)
                picks.append(i)
        return self._shown(got, t.with_rows(picks), len(t.rows))

    def _sort(self, s: dict, v: dict, got: Bundle):
        t = got.table
        if t is None:
            return Bundle(got.files, None, got.made, True), {"n": 0}
        at = t.at(v["column"])
        ranks = [_rank(r[at]) for r in t.rows]
        full, bare = [i for i, k in enumerate(ranks) if k], [i for i, k in enumerate(ranks) if not k]          # blanks stay at the end, whatever the direction
        full.sort(key=lambda i: ranks[i], reverse=v["down"])
        return self._shown(got, t.with_rows([*full, *bare][:v["top"]]), len(t.rows))

    def _sum(self, s: dict, v: dict, got: Bundle):
        t = got.table
        if t is None:
            return Bundle(got.files, None, got.made, True), {"n": 0}
        by, how = [t.at(c) for c in v["by"]], v["how"]
        cols = [t.at(c) for c in v["columns"]] if how != "count" else []
        groups: dict[tuple, dict] = {}
        skipped, total = 0, [[] for _ in cols]
        for i, r in enumerate(t.rows):
            k = tuple(unicodedata.normalize("NFKC", table.plain(r[b])) for b in by)
            g = groups.setdefault(k, {"show": [r[b] for b in by], "rows": 0, "n": [[] for _ in cols]})
            g["rows"] += 1
            for c, at in enumerate(cols):
                try:
                    n = table.number(r[at])
                except ValueError as exc:
                    if v["odd"] == "stop":
                        raise AIError("not_a_number", column=t.heads[at], value=table.plain(r[at])[:40], place=t.where[i] if t.where else "") from exc
                    skipped += 1
                    continue
                if n is not None:
                    g["n"][c].append(n)
                    total[c].append(n)
        if not by and not t.rows:
            groups = {}
        heads = [t.heads[b] for b in by] + ([self.say("data.count")] if how == "count" else [t.heads[c] if how == "sum" else self.say("data.reckoned", head=t.heads[c], how=self.say(f"data.{how}")) for c in cols])
        if v["label"] and len(heads) > len(by):
            heads[len(by)] = v["label"]
        both = v["count"] and how != "count"          # the total and, beside it, how many rows it was made of
        heads += [self.say("data.count")] if both else []
        rows = [g["show"] + ([Decimal(g["rows"])] if how == "count" else [_reckon(x, how) for x in g["n"]] + ([Decimal(g["rows"])] if both else [])) for g in groups.values()]
        foot = []
        if v["total"] and by and rows:
            foot = [[self.say("data.total"), *[None] * (len(by) - 1), *([Decimal(len(t.rows))] if how == "count" else [_reckon(x, how) for x in total] + ([Decimal(len(t.rows))] if both else []))]]
        out = table.Table(heads, rows, foot=foot)
        b, about = self._shown(got, out, len(t.rows))
        return b, about | ({"notes": [("odd_skipped", {"n": skipped})]} if skipped else {})

    def _write_table(self, sid: str, t: table.Table, name: str, clash: str) -> Node | None:
        suffix = name.rpartition(".")[2].lower()
        # the same table as .csv and as .xlsx: two different contents
        made = self.paper.write(sid, name, table.to_bytes(t, suffix, self.now), clash, f"{suffix}-{t.digest()}", rows=len(t.rows), table=t.sample())
        if made:
            self.paper.deeds[-1]["_data"] = made.data
        return made

    def _save(self, s: dict, v: dict, got: Bundle):
        t = got.table
        if t is None or not t.rows and not got.checked:          # an empty table is only worth a file when a check asked for it
            return Bundle(got.files, t, got.made, True), {"n": 0}
        chosen = [t.at(c) for c in v["columns"]]
        shown = t.only(chosen) if chosen else t
        ended = (lambda x: x.with_total(self.say("data.total"))) if v["total"] and not t.foot else (lambda x: x)
        if not v["split"]:
            made = [self._write_table(s["id"], ended(shown), tokens.fill(v["name"], self.day), v["clash"])]
        else:
            at, parts, made = t.at(v["split"]), {}, []
            for i, r in enumerate(t.rows):
                parts.setdefault(unicodedata.normalize("NFKC", table.plain(r[at])), []).append(i)
            if len(parts) > 200:
                raise AIError("too_many_parts", n=len(parts), column=v["split"])
            for value, picks in parts.items():
                name = v["name"] if "{value}" in v["name"] else re.sub(r"(\.\w+)$", r"_{value}\1", v["name"])
                safe = re.sub(r'[<>:"/\\|?*\x00-\x1f]|[. ]+$', "_", value) or "_"
                made.append(self._write_table(s["id"], ended(shown.with_rows(picks)), tokens.fill(name, self.day | {"value": safe}), v["clash"]))
        made = [m for m in made if m]
        return Bundle(got.files, t, [*got.made, *made]), {"n": len(made), "rows": len(t.rows), "table": shown.sample()}

    # -- the fork, and words ----------------------------------------------------------------------------------------
    def _check(self, s: dict, v: dict, got: Bundle):
        if v["what"] == "files":
            n = Decimal(len(got.files))
        elif got.table is None:
            n = Decimal(0)
        elif v["what"] == "rows":
            n = Decimal(len(got.table.rows))
        else:
            n = self._column(got.table, v["column"])
        limit = Decimal(str(v["n"]))
        holds = n >= limit if v["op"] == ">=" else n <= limit
        return Bundle(got.files, got.table, got.made, False, True), {"holds": holds, "n": table.plain(n), "limit": table.plain(limit), "op": v["op"]}

    @staticmethod
    def _column(t: table.Table, name: str) -> Decimal:
        at, total = t.at(name), Decimal(0)
        for i, r in enumerate(t.rows):
            try:
                total += table.number(r[at]) or 0
            except ValueError as exc:
                raise AIError("not_a_number", column=t.heads[at], value=table.plain(r[at])[:40], place=t.where[i] if t.where else "") from exc
        return total

    def _text(self, text: str, got: Bundle) -> str:
        t, files = got.table, got.files if got.told is None else got.told

        def more(word: str, arg: str) -> str | None:
            if word == "count" and not arg:
                return f"{len(t.rows) if t is not None else len(files):,}"
            if word == "list" and not arg:
                return "\n".join(n.base for n in files[:100]) or "-"
            if word == "made" and not arg:
                return "\n".join(n.name for n in got.made[:100]) or "-"
            if word == "table" and not arg:
                return "\n".join(" / ".join(table.money(c, h) if isinstance(c, (int, float, Decimal)) and not isinstance(c, bool) else table.plain(c) for c, h in zip(r, t.heads)) for r in ([t.heads, *t.rows[:50], *t.foot] if t is not None else [])) or "-"
            if word == "sum" and arg:
                return table.money(self._column(t, arg), arg) if t is not None else "0"
            return None
        if (len(t.rows) if t is not None else len(files)) == 1:          # "{count} files were moved" -> 1 file was moved
            text = _ONE.sub(lambda m: f"{m[1]}{'person' if m[2].lower() == 'people' else m[2]}{ {'were': ' was', 'are': ' is', 'have': ' has'}.get(m[3], '') if m[3] else ''}", text)
        return tokens.fill(text, self.day, more)

    def _note(self, s: dict, v: dict, got: Bundle):
        if got.idle and not got.checked:
            return Bundle(got.files, got.table, got.made, True), {"n": 0}
        text = self._text(v["text"], got)
        self.notes.append({"step": s["id"], "text": text})
        made = None
        if v["name"]:
            name = tokens.fill(v["name"], self.day)
            data = (text.rstrip("\n") + "\n").replace("\n", "\r\n").encode("utf-8-sig")
            made = self.paper.write(s["id"], name if "." in name.rsplit("/", 1)[-1] else name + ".txt", data, "number", text=text[:2000])
            self.paper.deeds[-1]["_data"] = data
        return Bundle(got.files, got.table, [*got.made, *([made] if made else [])]), {"n": 1, "text": text[:2000]}

    def _mail(self, s: dict, v: dict, got: Bundle):
        """A draft for the mail program of the PC (.eml). X-Unsent opens it for writing in Outlook; a person looks at it and sends it."""
        if got.idle and not got.checked:
            return Bundle(got.files, got.table, got.made, True), {"n": 0}
        m = EmailMessage(policy=SMTP.clone(raise_on_defect=False))
        to, subject, text = _one(self._text(v["to"], got)), _one(self._text(v["subject"], got)), self._text(v["text"], got)
        if to and not all(re.fullmatch(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+", x.strip()) for x in re.split(r"[,;、]", to)):
            raise AIError("bad_address", name=to[:80])
        if to:
            m["To"] = ", ".join(x.strip() for x in re.split(r"[,;、]", to))
        m["Subject"], m["X-Unsent"] = subject, "1"
        m.set_content(text)
        attached, name = [], tokens.fill(v["name"], self.day)
        as_text = bool(re.search(r"(?i)\.(txt|md)$", name))          # to be copied by hand into another program
        if v["attach"] and not as_text:
            for n in got.made or got.files:
                data = self.paper.read(n) if n.data != b"" else None
                if data is None:
                    raise AIError("zip_not_attached", name=n.base)
                if sum(len(x) for _, x in attached) + len(data) > MAX_READ // 5:
                    raise AIError("mail_too_big", mb=MAX_READ // 5 // 1024 ** 2)
                attached.append((n.base, data))
                m.add_attachment(data, maintype="application", subtype="octet-stream", filename=n.base)
            if attached:
                m.set_boundary("=_flowforge_" + hashlib.sha256(subject.encode()).hexdigest()[:24])          # the same draft gives the same bytes
        data = f"To: {to}\r\nSubject: {subject}\r\n\r\n{text}\r\n".encode("utf-8-sig") if as_text else m.as_bytes()
        look = hashlib.sha256(repr([to, subject, text, [a for a, _ in attached]]).encode()).hexdigest()
        made = self.paper.write(s["id"], name if as_text or name.lower().endswith(".eml") else name + ".eml", data, "number", look, text=f"{subject}\n\n{text}"[:2000], mail={"to": to, "subject": subject, "attached": [a for a, _ in attached]})
        self.paper.deeds[-1]["_data"] = data
        return Bundle(got.files, got.table, [*got.made, made]), {"n": 1, "text": f"{subject}\n\n{text}"[:2000]}


def _one(text: str) -> str:
    return re.sub(r"[\r\n]+", " ", text).strip()


def _reckon(values: list[Decimal], how: str) -> Decimal | None:
    if how == "sum":
        return sum(values, Decimal(0))
    if not values:
        return None
    return (sum(values) / len(values)).quantize(Decimal("0.01"), ROUND_HALF_UP) if how == "avg" else max(values) if how == "max" else min(values)


def _rank(value) -> tuple | None:
    text = table.plain(value)
    if text == "":
        return None
    d = table.date(value)
    if d:
        return (1, d.toordinal(), text)
    try:
        n = table.number(value)
        return (0, n, "") if n is not None else None
    except ValueError:
        return (2, 0, unicodedata.normalize("NFKC", text).casefold())


def _holds(cell, op: str, value) -> bool:
    a, b = unicodedata.normalize("NFKC", table.plain(cell)), unicodedata.normalize("NFKC", table.plain(value))
    if op in ("empty", "not_empty"):
        return (a == "") == (op == "empty")
    if op in ("contains", "not_contains"):
        return (b.casefold() in a.casefold()) == (op == "contains")
    if op == "month":
        d, m = table.date(cell), table.date(value)
        return bool(d and m and (d.year, d.month) == (m.year, m.month))
    da, db = table.date(cell), table.date(value)
    if da and db:
        x, y = da, db
    elif op in ("=", "!="):
        try:
            x, y = table.number(cell), table.number(value)
        except ValueError:
            x = y = None
        if x is None or y is None:
            x, y = a.casefold(), b.casefold()
    else:
        x, y = table.number(cell), table.number(value)
        if x is None or y is None:          # a blank is neither more nor less
            return False
    return {"=": x == y, "!=": x != y, ">=": x >= y if op == ">=" else False, "<=": x <= y if op == "<=" else False, ">": x > y if op == ">" else False, "<": x < y if op == "<" else False}[op]


def fixes(step: dict, exc: AIError) -> list[dict]:
    """Changes to the flow that would very likely help, for a button. Worked out by rules: a name that exists, a setting that allows it."""
    v, p, sid = step["set"], exc.params, step["id"]

    def change(code: str, spot: str, value, **more) -> dict:
        return {"code": code, "step": sid, "field": spot, "value": value, **more}
    if exc.code == "no_column":
        spots = [k for k, spec in flows.SPEC[step["do"]].items() if spec[0] == "column" and v[k] == p["column"]]
        many = [k for k, spec in flows.SPEC[step["do"]].items() if spec[0] == "columns" and p["column"] in v[k]]
        best = [p["best"]] if p["best"] else []
        text = next((k for k in ("text", "subject") if f"{{sum:{p['column']}}}" in str(v.get(k))), None)
        if text and best:
            return [change("use_column", text, v[text].replace(f"{{sum:{p['column']}}}", f"{{sum:{best[0]}}}"), name=best[0])]
        return [change("use_column", spots[0], h, name=h) if spots else change("use_column", many[0], [h if c == p["column"] else c for c in v[many[0]]], name=h) for h in best if spots or many]
    if exc.code == "folder_missing" and p["best"]:
        return [change("use_folder", "folder", p["best"], name=p["best"])]
    if exc.code == "heads_differ":
        return [change("fill_gaps", "gaps", "fill")]
    if exc.code == "not_a_number" and step["do"] == "sum":
        return [change("skip_odd", "odd", "skip")]
    if exc.code == "name_taken" and "clash" in v:
        return [change("number_names", "clash", "number")]
    if exc.code == "bad_name":
        spot = next((k for k in ("name", "to") if k in v and p["name"] in v[k]), None)
        return [change("use_name", spot, v[spot].replace(p["name"], p["better"]), name=p["better"])] if spot else []
    return []
