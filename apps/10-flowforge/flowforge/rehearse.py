"""The rehearsal: invented files that suit the flow, the flow run on them for real in a folder of its own, everything taken back again,
and then the days on which things go differently: no file, a name that is taken, another heading, a word where a number should be.

Of the real folder only names of columns are used, never a value.
"""
from __future__ import annotations

import datetime as dt
import os
import re
import shutil
import tempfile
from decimal import Decimal
from pathlib import Path

from ai_core.errors import AIError

from . import apply, engine, flow as flows, table, tokens, words
from .space import Node, Space, clean, key

TABLES = ("csv", "xlsx")


def _words(lang: str) -> dict:
    say = words.of(lang)
    some = lambda name, n: [say(f"made_up.{name}{i}") for i in range(1, n + 1)]          # noqa: E731
    return {"base": some("base", 3), "places": some("place", 3), "things": some("thing", 4), "heads": some("head", 3)} | {k: say(f"made_up.{k}") for k in ("other", "text", "odd")}


def _needs(flow: dict, find: dict, lang: str = "en") -> dict | None:
    """What a table has to contain so that the steps after this one can work on it. None: nobody reads it."""
    below = [s for s in flow["steps"] if find in flows.above(flow, s["id"])]
    if not any(s["do"] == "read" for s in below):
        return None
    kinds: dict[str, str] = {}
    keep: list[dict] = []
    summed, say = False, words.of(lang)

    def want(name: str, kind: str) -> None:
        if summed and (name in {say("data.count")} | {say("data.reckoned", head=c, how=say(f"data.{h}")) for c in kinds for h in ("avg", "max", "min")}):
            return          # comes into being on the way
        if name and (name not in kinds or kinds[name] == "word"):
            kinds[name] = kind
    for s in flows.order(flow):
        if s not in below:
            continue
        v = s["set"]
        if s["do"] == "keep":
            number = table.is_number(v["value"])
            other = re.fullmatch(r"\[(.+)\]", v["value"].strip())
            want(v["column"], "date" if v["op"] == "month" or table.date(tokens.fill(v["value"], tokens.of_day(dt.date(2026, 1, 1)))) else "number" if number or other or v["op"] in (">=", "<=", ">", "<") else "word")
            if other:
                want(other[1], "number")
            keep.append(v)
        elif s["do"] == "sum":
            for c in v["columns"]:
                want(c, "number")
            for c in v["by"]:
                want(c, "place")
            summed = True
        elif s["do"] == "sort":
            want(v["column"], "number" if v["down"] else "word")
        elif s["do"] == "dedupe":
            for c in v["columns"]:
                want(c, "word")
        elif s["do"] == "save":
            want(v["split"], "place")
            for c in v["columns"]:
                want(c, "word")
        elif s["do"] == "check":
            want(v["column"], "number")
        elif s["do"] in ("note", "mail"):
            for word, arg in tokens.used(v["text"]):
                if word == "sum":
                    want(arg, "number")
    return {"kinds": kinds, "keep": keep}


def _made_up(need: dict, like: list[str], lang: str, now: dt.datetime, nth: int) -> table.Table:
    say, kinds = _words(lang), dict(need["kinds"])
    heads = [h for h in like if h] or [*say["heads"]]
    for h in kinds:
        if not any(table.same(h) == table.same(x) for x in heads):
            heads.append(h)
    kind_of = {}
    for i, h in enumerate(heads):
        known = next((k for x, k in kinds.items() if table.same(x) == table.same(h)), None)
        kind_of[h] = known or ("date" if re.search(r"(?i)\bdate|\bdue\b|\bday\b|日付|年月日|日期|(?<!祝)日$", h) else "number" if re.search(r"(?i)qty|quantity|amount|price|cost|total|stock|level|hours|overtime|days|left\b|taken|£|数|額|金|円|価|点|量|金额", h) else "word")
    rows = []
    for r in range(4):
        row = []
        for c, h in enumerate(heads):
            kind = kind_of[h]
            row.append((now.date() - dt.timedelta(days=3 + r * 9 + nth)).isoformat() if kind == "date" else str((r + 1) * 1200 + c * 35 + nth * 500) if kind == "number" else say["places"][(r + nth) % 3] if kind == "place" else say["things"][(r + nth) % 4])
        rows.append(row)
    for n, v in enumerate(need["keep"]):          # two rows that meet the conditions, and two that do not
        at = next((i for i, h in enumerate(heads) if table.same(h) == table.same(v["column"])), None)
        if at is None:
            continue
        value = tokens.fill(v["value"], tokens.of_day(now.date()))
        other = re.fullmatch(r"\[(.+)\]", value.strip())
        beside = next((i for i, h in enumerate(heads) if other and table.same(h) == table.same(other[1])), None)
        for r in range(4):
            yes, now_value = r < 2, rows[r][beside] if beside is not None else value
            if v["op"] in (">=", "<=", ">", "<") and table.is_number(now_value):
                size, up = abs(table.number(now_value)) or Decimal(1), v["op"] in (">=", ">")
                limit = table.number(now_value)
                step = max(Decimal(1), (size * (r + 1) / 5).to_integral_value())
                rows[r][at] = table.plain(limit + step if up == yes else limit - step)
            elif v["op"] in (">=", "<=", ">", "<"):
                d = table.date(now_value) or now.date()
                rows[r][at] = (d + dt.timedelta(days=(r + 1) * (1 if (v["op"] in (">=", ">")) == yes else -1))).isoformat()
            elif v["op"] == "month":
                d = table.date(now_value) or now.date()
                rows[r][at] = (d.replace(day=5 + r) if yes else d.replace(day=1) - dt.timedelta(days=3 + r)).isoformat()
            elif v["op"] in ("=", "contains"):
                rows[r][at] = now_value if yes else rows[r][at]
            elif v["op"] in ("!=", "not_contains"):
                rows[r][at] = rows[r][at] if yes else now_value
            elif v["op"] in ("empty", "not_empty"):
                rows[r][at] = "" if yes == (v["op"] == "empty") else rows[r][at] or say["things"][r]
    return table.Table(heads, rows)


def _name(pattern: str, word: str, suffix: str) -> str:
    """A name that fits the pattern: Sales_* -> Sales_Sample A.xlsx, *invoice* -> Sample A invoice.pdf"""
    first, star, rest = re.sub(r"\.\*$", "", pattern).partition("*")
    gap = lambda a, b: " " if re.match(r"[A-Za-z0-9]{2}", a[-1:] + b[:1]) else ""          # noqa: E731
    text = f"{first}{gap(first, word)}{word}{gap(word, rest)}{rest.replace('*', '')}" if star else pattern
    text = re.sub(r"[?\[\]]", "1", text)
    return text if re.search(r"\.[A-Za-z0-9]{1,5}$", text) else f"{text}{suffix}"


def scene(flow: dict, root: Path, now: dt.datetime, lang: str = "en", like: dict[str, list[str]] | None = None, mb: int = 0) -> None:
    """Fills an empty folder: files that the flow is meant for, and beside them some that it has to leave alone."""
    say, day = _words(lang), tokens.of_day(now.date())
    for f in (s for s in flow["steps"] if s["do"] == "find"):
        v = f["set"]
        folder = root / clean(v["folder"], empty=True)
        folder.mkdir(parents=True, exist_ok=True)
        need = _needs(flow, f, lang)
        every = engine.patterns(v["names"], day)
        wanted, unwanted = [p for p in every if p[0] != "!"], [p[1:] for p in every if p[0] == "!"]
        limit = engine.back(now, v["older"] or v["newer"] or 0, v["unit"])
        old = limit - dt.timedelta(days=12)
        right, wrong = (old, now - dt.timedelta(days=0 if (now - limit).days < 2 else 1)) if v["older"] else (now - dt.timedelta(hours=5), old) if v["newer"] else (None, None)
        suffixes = [m[0] for p in wanted if (m := re.search(r"\.[A-Za-z0-9]{1,5}$", p))]
        length = v["bigger"] * mb + 100 if v["bigger"] else 0
        first = next((x for x in suffixes if x[1:].lower() in TABLES), ".xlsx") if need is not None else (suffixes or [".pdf"])[0]
        for i, word in enumerate(say["base"]):
            pattern = wanted[i % len(wanted)]
            stamp = right or now - dt.timedelta(days=6 + i * 24)
            suffix = (re.search(r"\.[A-Za-z0-9]{1,5}$", pattern) or [first])[0]
            if need is not None and suffix[1:].lower() not in TABLES:
                suffix = first
            name = _name(pattern, word, suffix)
            place = folder / name
            if place.exists():          # the pattern has no room for a second one
                continue
            _put(place, _made_up(need, (like or {}).get(f["id"], []), lang, now, i) if need is not None else None, say, now, stamp - dt.timedelta(hours=i), length)
            if (wrong or length) and i == 0:          # too old, too new or too small
                _put(folder / _name(pattern, say["base"][0] + "2", suffix), _made_up(need, (like or {}).get(f["id"], []), lang, now, 5) if need is not None else None, say, now, wrong or stamp)
        for p in unwanted:
            _put(folder / _name(p, say["base"][0], first), None, say, now, right or now - dt.timedelta(days=6), length)
        if not engine.fits(f"{say['other']}.docx", wanted):
            _put(folder / f"{say['other']}.docx", None, say, now, now - dt.timedelta(days=20))


def _put(path: Path, t: table.Table | None, say: dict, now: dt.datetime, stamp: dt.datetime, length: int = 0) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(table.to_bytes(t, path.suffix[1:].lower(), now) if t else (say["text"] + "\n").encode())
    if not t and length:
        os.truncate(path, length)
    os.utime(path, (stamp.timestamp(),) * 2)


def tree(root: Path) -> list[str]:
    return sorted((p.relative_to(root).as_posix() for p in root.rglob("*") if p.is_file()), key=key)


def _state(root: Path) -> dict:
    return {n: (apply.sha(root / n), (root / n).stat().st_mtime_ns) for n in tree(root)}


def rehearse(flow: dict, base: Path, now: dt.datetime, lang: str = "en", like: dict[str, list[str]] | None = None) -> dict:
    base.mkdir(parents=True, exist_ok=True)
    work = Path(tempfile.mkdtemp(prefix="r", dir=base))
    try:
        root = work / "files"
        root.mkdir()
        # "larger than 10 MB" is tried with 1 KB: a rehearsal shall not fill the disk. A made-up table cannot be padded, so there any size will do
        mb = 0 if any(s["set"].get("bigger") and _needs(flow, s, lang) is not None for s in flow["steps"]) else 100
        scene(flow, root, now, lang, like, mb)
        before = _state(root)
        result = engine.Run(flow, Space(root), now, lang, mb).work()
        out = {"result": result.public(), "before": sorted(before, key=key), "after": sorted(before, key=key), "undone": None, "days": [], "ok": False}
        if result.state == "error":
            return out
        apply.run(Space(root), result, work / "journal")
        out["after"] = tree(root)
        shutil.copytree(root, work / "later")
        left = apply.take_back(root, apply.Journal(work / "journal"))
        out["undone"] = not left and _state(root) == before
        out["ok"] = bool(out["undone"])
        out["days"] = _other_days(flow, root, work, now, lang, result, mb)
        return out
    finally:
        shutil.rmtree(work, ignore_errors=True)


def _other_days(flow: dict, root: Path, work: Path, now: dt.datetime, lang: str, usual: engine.Result, mb: int) -> list[dict]:
    def day(code: str, change, source: Path = root, when: dt.datetime = now) -> None:
        place = work / code
        shutil.copytree(source, place)
        if change(place) is False:
            return
        r = engine.Run(flow, Space(place), when, lang, mb).work()
        own = [n for s in finds for n in r.steps[s["id"]].get("files", []) if n in made]
        other = any(s["state"] != usual.steps[i]["state"] and "skipped" in (s["state"], usual.steps[i]["state"]) for i, s in r.steps.items())
        days.append({"code": code, "state": "other_way" if other and r.state == "ready" else r.state, "deeds": len(r.deeds), "notes": len(r.notes), "error": r.error, "names": [d["to"] for d in r.deeds if d["to"]][:3], "own": own[:3]})
    days: list[dict] = []
    made = {d["to"] for d in usual.deeds if d["do"] in ("write", "copy", "zip")}
    finds = [s for s in flow["steps"] if s["do"] == "find"]
    read = [n for s in finds if _needs(flow, s) is not None for n in usual.steps[s["id"]].get("files", [])]

    def none(place: Path):
        for s in finds:
            for n in usual.steps[s["id"]].get("files", []):
                (place / n).unlink(missing_ok=True)

    def taken(place: Path):
        spots = [d["to"] for d in usual.deeds if d["to"] and d["do"] != "write" and not d["over"] and not (place / d["to"]).exists()]
        for n in spots[:3]:
            _put(place / n, None, _words(lang), now, now)
        return bool(spots)

    def change_table(place: Path, how) -> bool:
        if not read:
            return False
        n = read[-1]
        t = table.read(n, (place / n).read_bytes())
        if how(t) is False:
            return False
        (place / n).write_bytes(table.to_bytes(t, n.rsplit(".", 1)[-1].lower(), now))
        return True
    number = next((c for s in flow["steps"] if s["do"] == "sum" and s["set"]["how"] != "count" for c in s["set"]["columns"]), None)
    wanted = number or next((s["set"]["column"] for s in flow["steps"] if s["do"] in ("keep", "sort")), None)

    def heading(t: table.Table):
        if not wanted:
            return False
        t.heads[t.at(wanted)] = f"{_words(lang)['base'][0]}"

    def odd(t: table.Table):
        if not number:
            return False
        t.rows[0][t.at(number)] = _words(lang)["odd"]
    day("no_files", none)
    if made:
        day("again", lambda _p: True, work / "later", now + dt.timedelta(days=1))          # does it take its own results for new work?
    day("name_taken", taken)
    try:
        day("other_heading", lambda p: change_table(p, heading))
        day("odd_number", lambda p: change_table(p, odd))
    except AIError:          # the column only comes into being on the way: nothing to disturb
        pass
    return days


def headings(space: Space, flow: dict, now: dt.datetime) -> dict[str, list[str]]:
    """The real headings, so that the invented tables look like those at hand. Nothing else is taken from the real files."""
    out = {}
    for s in flow["steps"]:
        if s["do"] != "find" or _needs(flow, s) is None:
            continue
        try:
            files = [n for n in space.scan(clean(s["set"]["folder"], empty=True), s["set"]["deep"]) if engine.fits(n.base, engine.patterns(s["set"]["names"], tokens.of_day(now.date()))) and n.suffix.lower().lstrip(".") in TABLES]
            if files and files[0].size < 5_000_000:
                out[s["id"]] = table.read(files[0].name, _bytes(files[0])).heads
        except (AIError, OSError):
            continue
    return out


def _bytes(node: Node) -> bytes:
    return node.real.read_bytes()
