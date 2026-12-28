"""Compares what the papers say with what one requirement asks for. Plain rules, no AI.

Every judge gets the material and returns the same thing:
{"status": met / partly / no / none, "why": [[code, params]], "need": {id: found?}, "evidence": [...], "facts": {...}}

It never says "compliant". It says what was found, word for word, and what is still missing. The decision stays with a person.
"""
from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date

from .reading import DONE, IS, RULE, WEAK, Paper, Unit, days, filled, negated, norm

MET, PARTLY, NO, NONE = "met", "partly", "no", "none"
YEAR = 366          # the document says "regularly" and gives no number: a year is the limit that this program sets
QUOTE = 200


@dataclass
class Material:
    papers: list[Paper]
    base: date
    pcs: list[dict] = field(default_factory=list)          # results of the check of single PCs
    hint: frozenset = frozenset()          # words of the question: they decide between sentences that fit equally well

    def __post_init__(self):
        self.by_id = {p.id: p for p in self.papers}
        self.units = [u for p in self.papers for u in p.units]


def quote(text: str) -> str:
    text = re.sub(r"\s*\n\s*", " ", text).strip()
    return text if len(text) <= QUOTE else text[:QUOTE - 1] + "…"


def pairs(u: Unit, row: list[str]) -> str:
    return " / ".join(f"{n}: {c}" if n else c for n, c in zip(u.columns, row) if c)


def cells(u: Unit, row: list[str], pattern: str) -> str:
    """A line of a list, cut down to its name and the cells that were meant."""
    parts = [f"{n}: {c}" if n else c for n, c in zip(u.columns, row) if c]
    meant = [p for p in parts[1:] if re.search(pattern, norm(p), re.I)]
    return " / ".join(parts if len(parts) <= 4 or not meant else [parts[0], *meant])


def first_cell(row: list[str]) -> str:
    return next((c for c in row if c), "")


class Result:
    def __init__(self, needs):
        self.need = {n: False for n in needs}
        self.evidence: list[dict] = []
        self.why: list[list] = []
        self.facts: dict = {}

    def add(self, unit: Unit | None, text: str, need: str = "", kind: str = "", day: date | None = None, **more) -> None:
        doc, name, label, source = (unit.doc, unit.name, unit.label, unit.source) if unit else ("pc", "", "", "pc")
        item = {"doc": doc, "name": name, "label": label, "source": source, "quote": quote(text), "need": need, "kind": kind or (unit.kind if unit else "setting"), "day": day.isoformat() if day else "", **more}
        for old in self.evidence:
            if (old["doc"], old["quote"]) == (item["doc"], item["quote"]):
                if need and "concern" not in (need, old["need"]) and need not in old["need"].split(","):
                    old["need"] = ",".join(filter(None, (old["need"], need)))
                return
        self.evidence.append(item)

    def got(self, need: str, unit: Unit | None, text: str, **more) -> None:
        self.need[need] = True
        self.add(unit, text, need, **more)

    def say(self, code: str, **params) -> None:
        if [code, params] not in self.why:
            self.why.append([code, params])

    def against(self, unit: Unit | None, text: str, code: str = "concern", day: date | None = None, **params) -> None:
        self.add(unit, text, "concern", day=day)
        self.say(code, **params)

    def close(self) -> dict:
        """The status from what was found."""
        for e in self.evidence:          # "Kept, except at the front desks": the proof itself takes something back
            if e["need"] != "concern" and not re.search(r": \d+ of \d+(?: within 14 days)?$", e["quote"]) and (_EXCEPT.search(norm(e["quote"])) or not e.get("rows") and e["kind"] != "pc" and short_of(norm(e["quote"]).split(" within ")[0])):
                self.say("not_all")
        got = [k for k, v in self.need.items() if v]
        bad = any(w[0] in _BAD for w in self.why)
        status = NONE if not self.evidence else MET if got and all(self.need.values()) and not bad else NO if not got and any(w[0] == "says_no" for w in self.why) else PARTLY
        told = {n for w in self.why for n in _SAID.get(w[0], ())}          # "only 3 of 4" already says what is missing
        missing = [k for k, v in self.need.items() if not v and k not in told]
        if status == PARTLY and missing and not (not got and any(w[0] in ("rule_only", "weak", "says_no", "draft") for w in self.why)):
            self.say("missing", items=missing)
        order = {"concern": 1}
        return {"status": status, "why": self.why, "need": self.need, "evidence": sorted(self.evidence, key=lambda e: order.get(e["need"], 0))[:8], "facts": self.facts}


_EXCEPT = re.compile(r"\b(?:except(?: for)?|apart from|with the exception of|should have been|other than|not (?:yet )?(?:all|every\w*|for the)|not in it|but not|still missing|only some)\b", re.I)
_SAID = {"old": ("done",), "count": ("all", "on", "mfa", "lock", "length", "set"), "low": ("length", "lock"), "expired": ("supported", "gone"), "late": ("fast",), "blanks": ("approved", "reason", "system", "checked"), "things": ("phone", "pc"), "late_removal": ("closed",)}
_BAD = {"concern", "late_removal", "things", "missing", "old", "rule_only", "weak", "low", "blanks", "says_no", "late", "count", "expired", "draft", "no_day", "unlisted", "no_version", "no_list", "expiry", "complexity", "shared", "few_controls", "no_statement", "not_controlled", "late_rule", "no_number", "not_all", "failed", "not_everybody", "ran_out", "only_named", "only_similar", "not_said", "asks_more", "second_part", "slower", "review_due"}
Judge = Callable[[Material], dict]


# ---------------------------------------------------------------- looking for sentences
def lines(u: Unit) -> list[tuple[str, str]]:
    if u.sentences:
        return u.sentences
    kind = RULE if u.kind == "rule" and not u.rows else DONE if u.kind == "record" else IS
    return [(pairs(u, r), WEAK if re.search(r"\b(?:planned|postponed|to do|tbc|tbd|pending|not started|outstanding)\b", " ".join(r), re.I) else kind) for r in u.rows]


def said(m: Material, near: str, kinds: tuple[str, ...], where: tuple[str, ...] = (), draft: bool = False, lists: bool = True):
    """(unit, sentence, kind) for every sentence that has the topic in itself or in its heading."""
    t = re.compile(near, re.I)
    for u in m.units:
        if u.draft != draft or where and u.kind not in where or not lists and u.rows:
            continue
        head = bool(t.search(norm(f"{u.label} {u.head}")))
        for s, k in lines(u):
            if k in kinds and (head or t.search(norm(s))):
                yield u, s, k


OWN = ("rule", "notice", "record", "ledger", "setting", "contract")
_OFF = re.compile(r"(?:^|[:=\s])(?:off|disabled|not (?:enabled|active|installed|configured|set|available|on|yet)|inactive|no|none|n)\W*$", re.I)


def find(m: Material, r: Result, near: str, needs: dict[str, str], kinds: tuple[str, ...], where: tuple[str, ...] = (), lists: bool = True, skip: str = "", denied: bool = False, prefer: tuple[str, ...] = ("setting", "record", "rule")) -> None:
    """Fills r.need with the best sentence for each thing that is asked for. A sentence that says the opposite counts only with ``denied``."""
    pool = [(u, s, k, norm(s)) for u, s, k in said(m, near, kinds, where or OWN, lists=lists)]
    pool = [x for x in pool if (denied or x[0].rows or not (negated(x[1]) or _OFF.search(x[3]))) and not (skip and re.search(skip, x[3], re.I))]
    papers: dict[str, set] = {}
    hits: dict[str, list] = {}
    pool2 = None
    for need, pattern in needs.items():
        p = re.compile(pattern, re.I)
        if not any(p.search(x[3]) for x in pool):          # "The password was the one from the box. I have changed it." says it in two sentences
            pool2 = pool2 if pool2 is not None else [x for x in _twos(m, near, kinds, where or OWN) if not (skip and re.search(skip, x[3], re.I)) and (denied or not negated(x[4]))]
            hits[need] = [((u.kind in prefer) + (k == kinds[0]) - .5, u, s) for u, s, k, line, _ in pool2 if p.search(line)]
            for _, u, _ in hits[need]:
                papers.setdefault(u.doc, set()).add(need)
            continue
        hits[need] = [((.4 if u.kind == "rule" and prefer[0] != "rule" else u.kind in prefer) + (k == kinds[0]) + 2 * bool(re.search(near, line, re.I)) + min(len(line), 120) / 300, u, s) for u, s, k, line in pool if p.search(line) and (denied or not u.rows or not _denied(line, p))]
        for _, u, _ in hits[need]:
            papers.setdefault(u.doc, set()).add(need)
    for need, found in hits.items():
        if found:
            _, u, s = max(found, key=lambda h: h[0] + 1.5 * len(papers[h[1].doc]))
            row = next((x for x in u.rows if pairs(u, x) == s), None)
            r.got(need, u, cells(u, row, needs[need]) if row else s, day=u.day)


def _denied(line: str, p: re.Pattern) -> bool:
    """A line of a list can hold several statements. Only the one that is meant is asked whether it says no."""
    parts = [x for x in re.split(r" / |(?<=[.!?;]) ", line) if p.search(x)]
    return bool(parts) and all(negated(x) or _OFF.search(x) for x in parts)


def _twos(m: Material, near: str, kinds: tuple[str, ...], where: tuple[str, ...]) -> list[tuple]:
    """Two sentences that follow each other, read as one: (unit, both, kind of the second, both as one line, the second)"""
    out = []
    for u in m.units:
        if u.draft or u.rows or u.kind not in where:
            continue
        for (a, _), (b, k) in zip(u.sentences, u.sentences[1:]):
            line = re.sub(r"[.!?]+$", "", norm(a)) + "; " + norm(b)
            if k in kinds and re.search(near, line, re.I) and len(line) < 320 and f"{a} {b}" in re.sub(r"\s+", " ", u.text):
                out.append((u, f"{a} {b}", k, line, b))
    return out


def fallback(m: Material, r: Result, near: str, needs: dict[str, str]) -> None:
    """Nothing firm was found: does a paper say that it is not done, is it only wished for, or only a draft?"""
    pattern = re.compile("|".join(f"(?:{p})" for p in needs.values()), re.I)
    for code, kinds, draft in (("says_no", (RULE, IS, DONE, WEAK), False), ("weak", (WEAK,), False), ("draft", (RULE, IS, DONE, WEAK), True)):
        for u, s, _ in said(m, near, kinds, draft=draft, lists=code == "draft"):
            if (code != "says_no" or negated(s)) and pattern.search(norm(s)):
                r.against(u, s, code, day=u.day)
                return


# what takes something back: "still", "not yet", "forgot"
_GAP = re.compile(r"\b(?:still (?:has|have|had|the|on|uses?|using|runs?|running|open|there|works?|active|enabled|logged|to do|need\w*|not|waiting)|not (?:yet|all|every\w*|everyone|enabled|installed|available|active|updated|done|set|switched|turned|been|covered|protected|changed|removed|working|possible)|(?:is|are|was|were|has|have|had|do|does|did)(?: not|n't) (?:have|been|got|set|switched|turned|enabled|installed|updated|protected|covered|done|changed|removed|disabled|closed|locked|used|running|finished|gone|on\b|working|happened)|"
                  r"never (?:been|got|set|changed|done|happened|removed|closed|switched)|forg[eo]t\w*|missed|missing|overdue|failed|except(?: for)?|apart from|only (?:for |on |the )?(?:admin\w*|some|\d|two|three|half|part)|exempt|excluded|waiting for|without a (?:password|pin|lock)|no (?:password|pin|lock|antivirus|protection|updates?|mfa|second)\b|nobody (?:knows|has|did|remember)|same as (?:always|before)|default password|out of date|behind)\b", re.I)
_SOLVED = re.compile(r"\b(?:have|has|had|I|we|he|she|they|was|were|now|since)\b[^.]{0,40}\b(?:changed|removed|deleted|disabled|switched|turned|fixed|replaced|updated|closed|sorted|done|installed|set|put|blocked|enabled)\b", re.I)
_BAD_CELL = re.compile(r"^(?:no(?:ne)?\b.{0,40}|off\b.*|disabled\b.*|inactive|not (?!appl|requ|need).{2,40}|missing.*|failed.*|error.*|x|✗|✘|optional|partly.*|partial.*|some .*|admin\w*(?: only| accounts?)?|only .*|expired.*|out of date.*|never|n)$", re.I)


def short_of(line: str) -> bool:
    """"11 of the 12 confirm with a code": one is missing."""
    return any(int(a) < int(b) for a, b in re.findall(r"\b(\d{1,4}) (?:out )?of (?:the |our |all )?(\d{1,4})\b", line))


def concerns(m: Material, r: Result, watch: str, skip: str = "", most: int = 2, cell: str = "") -> None:
    """The other side: does any paper say that this is not so everywhere? One such line weighs more than ten that say it is. ``cell``: the columns that are meant."""
    found = 0
    for u in m.units:
        if found >= most or u.draft or u.kind == "contract":
            continue
        for row in u.rows if cell else ():
            text = norm(" / ".join(row))
            bad = next((c for c, n in zip(row, u.columns) if c and _BAD_CELL.match(norm(c).strip()) and re.search(cell, norm(n), re.I)), None)
            if bad and not (skip and re.search(skip, text, re.I)):
                r.against(u, cells(u, row, re.escape(norm(bad))), day=u.day)
                found += 1
                break
        for i, (s, k) in enumerate(u.sentences):
            line = norm(s)
            if k == RULE or not re.search(watch, line, re.I) or not (_GAP.search(line) or short_of(line)) or skip and re.search(skip, line, re.I):
                continue
            rest = " ".join([line, *(norm(x) for x, _ in u.sentences[i + 1:i + 2])])
            if _SOLVED.search(re.sub(r"\bnot\b.*?(?=[.,;]|$)", "", rest)) and not re.search(r"\bstill\b", rest[len(line):], re.I):
                continue
            r.against(u, s, day=u.day)
            found += 1
            break


def rule(near: str, needs: dict[str, str], watch: str = "", skip: str = "", lists: bool = False, denied: bool = False) -> Judge:
    """A process: a rule that contains all of ``needs``."""
    def run(m: Material) -> dict:
        r = Result(needs)
        find(m, r, near, needs, (RULE, IS), lists=lists, skip=skip, denied=denied, prefer=("rule",))
        if not any(r.need.values()):
            fallback(m, r, near, needs)
        elif watch:
            concerns(m, r, watch)
        return r.close()
    return run


def shown(near: str, needs: dict[str, str], watch: str = "", skip: str = "", pc: Callable | None = None, need: str = "", cell: str = "", lists: bool = True, rule_ok: bool = False, denied: bool = False) -> Judge:
    """Something that shows it is really so: a setting, a record, a report, the check of the PCs. A rule alone is only half of it."""
    def run(m: Material) -> dict:
        r = Result(needs)
        find(m, r, near, needs, (IS, DONE), ("setting", "record", "notice", "ledger", "contract"), lists=lists, skip=skip, denied=denied)
        if not all(r.need.values()):          # a policy can also describe how it is: "Windows Firewall is on"
            left = {n: p for n, p in needs.items() if not r.need[n]}
            only = Result(left)
            find(m, only, near, left, (RULE, IS, DONE), ("rule",), lists=lists, skip=skip, denied=denied)
            r.evidence += only.evidence
            if any(only.need.values()):
                if rule_ok:
                    r.need.update({k: v for k, v in only.need.items() if v})
                else:
                    r.say("rule_only")
        if pc and m.pcs:
            from_pcs(m, r, need or next(iter(needs)), pc)
        if not r.evidence:
            fallback(m, r, near, needs)
        elif watch or cell:
            concerns(m, r, watch or "(?!)", skip, cell=cell)
        return r.close()
    return run


def from_pcs(m: Material, r: Result, need: str, ok: Callable[[dict], bool | None]) -> None:
    """The results of the check of single PCs count for more than a sentence in a paper. None = this PC could not say."""
    known = [(p, v) for p in m.pcs if (v := ok(p)) is not None]
    if not known:
        return
    good, bad = [p for p, v in known if v], [p["name"] for p, v in known if not v]
    r.facts.update(pcs=len(known), pcs_ok=len(good))
    r.why[:] = [w for w in r.why if w[0] not in ("rule_only", "weak", "missing")]         # what is set is known now
    r.need[need] = not bad
    r.evidence.insert(0, {"doc": "pc", "name": "", "label": "", "source": "pc", "quote": ", ".join(bad) or "OK", "need": need, "kind": "pc", "day": max(p["checked"] for p, _ in known), "ok": len(good), "of": len(known)})
    if bad:
        r.say("count", ok=len(good), of=len(known), names=bad[:6])


_DO = r"\b(?:review\w*|check\w*|went through|gone through|going through|looked (?:at|through|over)|audit\w*|clean(?:ed)?[- ]?(?:up|out)?|tid(?:y|ied)\w*|removed|deleted|disabled|closed|switched off|turned off|revoked|taken away|took away|uninstalled|withdrawn)\b"


def dated(near: str, act: str = _DO, watch: str = "", skip: str = "", also: Callable[[Material, Result], None] | None = None, within: int = YEAR) -> Judge:
    """"Regularly": a record with a date that shows it was done, and not too long ago."""
    t, a = re.compile(near, re.I), re.compile(act, re.I)

    def run(m: Material) -> dict:
        r, hits = Result(["done"]), []
        for u in m.units:
            if u.draft or u.kind in ("contract",) or skip and re.search(skip, norm(u.label), re.I):
                continue
            when = column(u, r"\b(?:last (?:review|check|look)\w*|review\w*|checked|last gone through)\b") if u.rows and t.search(norm(f"{u.head} {u.label}")) and column(u, r"\bsetting\b") < 0 else -1
            if when >= 0 and (seen := [d for x in u.rows for d in days(x[when], u.year) if d <= m.base]):      # the list says itself when it was gone through
                hits.append((True, max(seen), u, f"{u.columns[when]}: {max(seen).isoformat()}"))
                continue
            for s, k in lines(u):
                line = norm(s)
                if k not in (DONE, IS) or not a.search(line) or not (t.search(line) or t.search(norm(u.label))) or negated(s) or skip and re.search(skip, line, re.I):
                    continue
                if k == IS and (u.kind == "rule" or not u.rows and not re.search(r"\b\w+ed\b|\bgone\b", line)):
                    continue
                own = [d for d in days(s, u.year) if d <= m.base]
                hits.append((bool(own), max(own) if own else u.day if u.day and u.day <= m.base else date.min, u, s))
        if hits:
            newest = max(h[1] for h in hits)          # a sentence with a day of its own goes before one that only stands in a dated paper
            _, day, u, text = max(hits, key=lambda h: ((newest - h[1]).days < 45 and h[0], h[1], len(norm(h[3]))))
            r.got("done", u, text, day=None if day == date.min else day)
            if day == date.min:
                r.say("no_day")
            else:
                r.facts["last"] = day.isoformat()
                if (m.base - day).days > within:
                    r.say("old", day=day.isoformat(), days=(m.base - day).days)
        else:
            find(m, only := Result(["done"]), near, {"done": act + r"|\b(?:regular(?:ly)?|quarterly|monthly|annual(?:ly)?|every (?:\w+ )?(?:months?|quarter|year)|once a (?:year|month|quarter)|twice a year|six[- ]month\w*)\b"}, (RULE, IS), ("rule", "contract", "notice"), lists=False, skip=skip)
            if only.evidence:
                r.evidence += only.evidence
                r.say("rule_only")
        if also:
            also(m, r)
        if not r.evidence:
            fallback(m, r, near, {"done": act})
        elif watch:
            concerns(m, r, watch, skip)
        return r.close()
    return run


# ---------------------------------------------------------------- lists
def column(u: Unit, pattern: str) -> int:
    return next((i for i, c in enumerate(u.columns) if re.search(pattern, norm(c), re.I)), -1)


def ledger(topic: str, cols: dict[str, str], rows: str = "", skip_rows: str = "", least: int = 1, never: str = "") -> Judge:
    """A list with these columns, and the cells filled in."""
    def run(m: Material) -> dict:
        r, best = Result(cols), None
        for u in m.units:
            if not u.rows or u.draft or not re.search(topic, norm(f"{u.head} {u.label} {' '.join(u.columns)}"), re.I) and not (rows and sum(bool(re.search(rows, norm(" ".join(x)), re.I)) for x in u.rows) >= 2) or never and column(u, never) >= 0:
                continue
            mine = [x for x in u.rows if (not rows or re.search(rows, norm(" ".join([u.label, *x])), re.I)) and not (skip_rows and re.search(skip_rows, norm(" ".join(x)), re.I))]
            at = {k: column(u, p) for k, p in cols.items()}
            score = (sum(i >= 0 for i in at.values()), len(mine))
            if len(mine) >= least and score[0] and (best is None or score > best[0]):
                best = (score, u, mine, at)
        if best:
            _, u, mine, at = best
            r.need.update({k: i >= 0 for k, i in at.items()})
            r.facts.update(rows=len(mine), table=u.label)
            r.add(u, f"{u.label}: {', '.join(c for c in u.columns if c)} ({len(mine)} rows)", ",".join(k for k, v in r.need.items() if v), day=u.day, rows=len(mine))
            empty = [x for x in mine if any(i >= 0 and not filled(x[i]) for i in at.values())]
            if empty:
                r.against(u, pairs(u, empty[0]), "blanks", cells=sum(not filled(x[i]) for x in mine for i in at.values() if i >= 0), rows=len(mine))
        return r.close()
    return run


def first(*judges: Judge) -> Judge:
    """The first way that finds anything at all: the list itself before a sentence about lists."""
    def run(m: Material) -> dict:
        for j in judges:
            out = j(m)
            if out["evidence"]:
                return out
        return out
    return run


def either(*judges: Judge) -> Judge:
    """The best answer of several ways to show the same thing."""
    order = {MET: 3, PARTLY: 2, NO: 1, NONE: 0}

    def run(m: Material) -> dict:
        return max((j(m) for j in judges), key=lambda x: (order[x["status"]], sum(x["need"].values())))
    return run


def number(m: Material, near: str, pattern: str, kinds=(IS, DONE, RULE), where: tuple[str, ...] = OWN, skip: str = "") -> list[tuple[int, Unit, str, str]]:
    """Values such as "at least 12 characters" together with the sentence they stand in."""
    out = []
    for u, s, k in said(m, near, kinds, where):
        line = _digits(norm(s))
        if skip and re.search(skip, line, re.I):
            continue
        for x in re.finditer(pattern, line, re.I):
            if value := next((g for g in x.groups() if g), None):
                out.append((int(value), u, s, k))
    return out


_WORDS = {w: str(i) for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen".split())}


def _digits(text: str) -> str:
    """"twelve characters" -> "12 characters" """
    return re.sub(rf"\b(?:{'|'.join(_WORDS)})\b", lambda m: _WORDS[m.group().lower()], text, flags=re.I)
