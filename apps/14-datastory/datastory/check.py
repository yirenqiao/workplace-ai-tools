"""Does every number of a sentence agree with the table? Plain code, no model.

It is not enough that a number occurs somewhere. "Dunmere rose by 12%" is wrong when the 12% belongs to Wexcliffe, when it belongs to another
year, or when it was a fall. So the sentence is read first: which groups, which periods, which measure, which direction. From these the
possible values are calculated, and the number has to be one of them. What agrees gets a link to its calculation; what does not agree
gets a reason, and the number that would be right.

ok | subject | period | direction | unit | value | top ("the highest" that is not) | skip (nothing to check: top 3, "per 1 kg")
unsure: the sentence does not say clearly enough what is meant ("the pool" where the table has Swimming). That is not the same as wrong.
"""
from __future__ import annotations

import re
import unicodedata
from collections import Counter
from functools import lru_cache

from ai_core.words_en import stem

from . import when
from .calc import COUNTED, PLAN, Cube, leaves
from .find import per, two, val, windows
from .words import Words, parts_of

_N = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_KANJI = {c: i for i, c in enumerate("〇一二三四五六七八九十")} | {"两": 2}
_SCALE = {"億": 1e8, "亿": 1e8, "万": 1e4, "千": 1e3, "百万": 1e6, "million": 1e6, "billion": 1e9, "thousand": 1e3, "k": 1e3, "m": 1e6, "mn": 1e6, "bn": 1e9}
_UNITS = r"dollars?|pounds?|pence|euros?|yen|people|persons?|members?|visitors?|passengers?|patients?|records?|crates?|kwh|mwh|kg|tonnes?|tons?|t(?![a-z])|g(?![a-z])|m3|mm(?![a-z])|cm(?![a-z])|km|miles?|litres?|l(?![a-z])|minutes?|mins?(?![a-z])|hours?|hrs?(?![a-z])|°c|p(?![a-z\d])|百万円|千円|万円|円|元|ドル|人|名|件|個|个|冊|册|本|枚|台|回|次|キロ|トン|吨|立方米|℃|度|点|分|秒|時間(?!帯)|小时|歳|戸|世帯|箱|食|匹|頭"
_TOKEN = re.compile(rf"""(?P<sign>(?<![A-Za-z\d])[+\-−▲△])?(?P<cur>[£$€]\s?)?(?<![A-Za-z\d.,])(?P<n>{_N})(?:(?P<s5>k|mn?|bn)(?![a-z\d³/]))?\s?
  (?:(?P<s1>億|亿)(?:(?P<n2>{_N})(?P<s2>万))?|(?P<s3>百万|万|千)(?!\d*つ)(?P<n3>{_N})?|(?P<s4>million|billion|thousand)(?![a-z]))?\s?
  (?P<u>%|percentage[\s-]points?|per\s?cent\spoints?|per\s?cent(?!age)|pp(?![a-z])|-?fold|成(?![功人長])|割(?!合|っ|る|り)(?:(?P<bu>\d)分)?|ポイント|pt|个百分点|百分点|points?|倍|times|x(?![a-z])|(?:か|カ|ヶ|ケ|箇|个)月間?|months?|四半期|quarters?|年間|年連続|年(?=の間|続)|years?|weeks?|週間|周(?!年)|日間|days?|(?:st|nd|rd|th)(?![a-z])|位|番目|つ|か所|カ所|{_UNITS})?""", re.I | re.X)
_COUNTS = {w: i for i, w in enumerate("zero one two three four five six seven eight nine ten eleven twelve".split())}
_PART = {"third": 100 / 3, "quarter": 25, "fifth": 20, "sixth": 100 / 6, "eighth": 12.5, "tenth": 10}
_WORDY = re.compile(r"(?P<half>半分|半数|半減|一半|(?<!first )(?<!second )(?<!latter )\bhalf\b(?!-|\s(?:the |a )?years?|\sterm)|halved)|(?P<two>倍増|翻倍|翻了一番|\bdoubled?\b|\btwice\b)|(?P<three>\b(?:tripled?|trebled?|threefold)\b)|(?P<four>\b(?:quadrupled?|fourfold)\b)|(?P<k>[一二三四五六七八九十两]{1,2})(?P<ku>割|倍|位|成|(?:か|カ|ヶ|个)月)|(?P<ord>second|third|fourth|fifth)[- ](?=largest|highest|biggest|busiest|most|smallest|lowest)"
                    r"|\b(?P<many>a|one|two|three|four|nine)[- ](?P<part>third|quarter|fifth|sixth|eighth|tenth)s?\b(?=\s(?:of\b|more|less|fewer|higher|lower|smaller|larger|up|down|on|to|in|over|between|since|compared|drop|fall|rise|increase|cut)|[,.;:)]|$)|\b(?P<word>two|three|four|five|six|seven|eight|nine|ten) times\b|\b(?P<of>one|two|three|four|five|six|seven|eight|nine)(?: [a-z]+)? (?:in|out of)(?: every)? (?P<all>two|three|four|five|six|seven|eight|nine|ten)\b", re.I)
_BASE = [(re.compile(r"^(百万)"), 1e6), (re.compile(r"^(千|thousand\s?)"), 1e3), (re.compile(r"^(十億|billion\s?)"), 1e9), (re.compile(r"^(億|亿)"), 1e8), (re.compile(r"^(万)"), 1e4), (re.compile(r"^(million\s?)"), 1e6)]
_SAME = {"pound": "£", "euro": "€", "dollar": "$", "ドル": "$", "円": "yen", "人": "people", "名": "people", "人次": "people", "person": "people", "member": "people", "visitor": "people", "passenger": "people", "patient": "people", "件": "record", "箱": "crate", "percent": "%", "per cent": "%", "％": "%", "分": "minute", "min": "minute",
         "个": "個", "册": "冊", "次": "回", "キロ": "kg", "立方米": "m3", "吨": "t", "トン": "t", "tonne": "t", "ton": "t", "l": "litre", "℃": "°c"}
_QUALIFIER = r"(?:about|around|roughly|nearly|almost|approximately|approx\.?|just|only|some|well|over|under|no more than|more than|less than|fewer than|no less than|as much as|as many as|up to|at least|above|below|slightly|a little|exactly|another|(?:a |by )?further|an (?:extra|additional)|by|of|a|an|the|to|full)"
_JOIN = re.compile(r"^(?:産|分|期|度)?\s*(?:から|より|〜|~|-|–|—|至|到|to|through|until|and)\s*(?:the\s)?$", re.I)
_END = re.compile(r"[。！？\n\u3000]|;\s|(?<=[a-z\d%)’'”\"])(?<!approx)(?<!\bvs)(?<!\bst)(?<!\bno)[.!?](?=\s|$)", re.I)
# English: what stands in front of a period or a group that another is compared with
_THAN = re.compile(r"(?:\bthan(?: (?:it|they) (?:was|were|had been)| that| those)?(?: (?:in|on|at|during|for|of|from))?|\b(?:compared|comparison) (?:with|to)(?: (?:in|that of|those of|the figure for))?|\bagainst(?: (?:in|that of))?|\bversus|\bvs\.?|\bsince|\b(?:up|down|higher|lower|rise|fall|increase|decrease|drop|growth|improvement|%|per cent) (?:from|on)|\bahead of|\bbehind|\bovertook|\bovertaking|\bovertaken|\bpass(?:ed|ing)|\bbeat(?:ing)?|\bunlike|\bnot|\brather than)(?: (?:the|its|their|in|a))*\s$", re.I)
_YEAR_BACK = r"(?:a year (?:earlier|before|ago)|one year earlier|(?:twelve|12) months (?:earlier|before)|the (?:previous|prior|preceding) (?:financial )?year|the year before|last year)"
_OVER = re.compile(r"\b(?:a good|(?<!turned )(?<!turning )over|(?<!no )more than|no (?:less|fewer) than|above|at least|exceed(?:ed|ing|s)?|upwards of|in excess of|past|topped|passed)\s(?:the )?$", re.I)
_UNDER = re.compile(r"\b(?:under|(?<!no )less than|(?<!no )fewer than|no more than|below|almost|nearly|not quite|(?<!added )(?<!adds )(?<!add )(?<!came )(?<!went )(?<!is )(?<!was )(?<!are )(?<!were )(?<!back )(?<!shot )(?<!rose )(?<!climbed )(?<!jumped )up to|at most|short of)\s$", re.I)
_SIZE = {(a, b): n for a, row in {"day": {"day": 1}, "week": {"day": 7, "week": 1}, "month": {"month": 1}, "quarter": {"month": 3, "quarter": 1}, "half-year": {"month": 6, "quarter": 2, "half": 1}, "year": {"month": 12, "quarter": 4, "half": 2, "year": 1, "fiscal": 1}}.items() for b, n in row.items()}


# words that mean the same kind of number; only used when a sentence does not name the column itself
_KIN = [set(x.split()) for x in ("sales turnover revenue takings income sold sell earn earned took brought net value", "spend spending spent cost costs costed expenditure paid pay bill bills", "visits visitors footfall attendance came", "journeys passengers trips rides", "staff employees headcount employ full-time equivalents",
                                 "profit loss surplus deficit earned made", "waste wasted thrown bin binned leftover", "loans borrowed issues lent borrow", "calls phoned answered", "orders order", "jobs job repairs", "absence sickness sick", "rainfall rain", "punctuality punctual on-time time")]
_LESS = re.compile(r"\b(?:down|in the red|loss(?:es)?|lost|deficit|shortfall|minus|negative|overdrawn|under|below|less|saving|saved|in the red|refund)\b", re.I)
# words that make the meaning of a number open: each of them, the rest, usually, so far
_VAGUE = re.compile(r"\b(?:each of|apiece|of (?:them|these|those|it|its|which)|the (?:rest|others?|remaining|remainder)|usual(?:ly)?|normal(?:ly)?|typical(?:ly)?|seldom|rarely|never|no (?:full )?(?:day|week|month|quarter|year)|so far|half-?way|at any|in one day|one (?:order|day|customer|trip|visit)|longest|shortest|instead of|rather than|turn of the year|(?:has|have) not|since[.,;]|since$|in the (?:first|second|third|fourth)(?=[.,;]|$)|(?:first|second|third|last|final) (?:day|week|weekend|month)|the first in which|since then|as if|would have|out of|of every|in every)\b", re.I)
_EXTREME = re.compile(r"\b(?:highest|lowest|best|worst|peak(?:ed|ing)?|record|maximum|minimum|never|top(?:ping|ped|s)|dip(?:ping|ped|s)|no (?:full )?(?:day|week|month|quarter|year))\b", re.I)
_NEUTRAL = re.compile(r"\b(?:chang(?:e[ds]?|ing)|differ(?:s|ed|ence)?|gap|apart|separat(?:e[ds]?|ing)|margin|within|swing|swung|moved)\b", re.I)
_TO = re.compile(r"\b(?P<verb>rose|risen|grew|grown|climbed|jumped|increased|went up|moved up|leapt|soared|fell|fallen|dropped|declined|decreased|shrank|shrunk|sank|slipped|slid|plunged|went down|came down|(?:was|were|is|are) (?:up|down)|(?<!added )(?<!adds )(?<!add )up|down)\b(?: again| back| further| steadily| slowly| sharply)?(?: from [^,;.]*?(?:[.,]\d[^,;.]*?)*)? to (?:just |only |about |around |nearly |almost |over |more than |some |roughly |a |the )*$", re.I)
_WITHOUT = re.compile(r"\b(?:excluding|without|leav(?:e|ing) .{3,40} (?:aside|out)|(?:take|taking|strip|stripping) .{3,40} out|apart from|other than|aside from|not counting|setting .{3,40} aside|ignoring|everything (?:else|but)|all (?:the )?others?)\b", re.I)


def flat(text: str) -> str:
    """Full width to half width, without changing any position."""
    return "".join(n if c != "\u3000" and len(n := unicodedata.normalize("NFKC", c)) == 1 else c for c in text)


def base_unit(unit: str) -> tuple[str, float]:
    """£000 -> (£, 1000); tonnes -> (kg, 1000); 千円 -> (yen, 1000)"""
    u, factor = flat(unit).strip().lower(), 1.0
    if u[:1] in ("£", "$", "€"):
        sign, factor, rest = parts_of(u)
        return sign or rest, factor
    if u in ("p", "pence"):
        return "£", .01
    for pattern, f in _BASE:
        if pattern.match(u):
            u, factor = pattern.sub("", u, 1).strip(), f
            break
    u = _SAME.get(u, _SAME.get(u.rstrip("s"), u))
    u = u.rstrip("s") if u in ("hours", "hrs", "seconds", "secs", "minutes", "litres") else u
    if u == "t":
        return "kg", factor * 1000
    if u in ("hour", "hr", "h", "時間", "小时"):
        return "minute", factor * 60
    if u in ("second", "sec", "秒"):
        return "minute", factor / 60
    if u == "mwh":
        return "kwh", factor * 1000
    return u, factor


_TOP = re.compile(r"(?P<no>\b(?:second|third|fourth|fifth|\d+(?:st|nd|rd|th)|one of (?:the|our|its|their)|among (?:the|our|its|their)|next|joint)[ -])?\b(?P<word>(?P<hi>highest|largest|biggest|busiest)|lowest|smallest|fewest|quietest)\b(?P<tail>(?:\s[a-z-]+){0,5})", re.I)
_TOP_OTHER = re.compile(r"\b(?:shares?|rises?|falls?|increases?|drops?|jumps?|changes?|gaps?|loss(?:es)?|growth|gains?|since|swings?|leaps?|differences?|deficits?|averag\w+|combined|together|remaining)\b", re.I)
_TOP_TIME = re.compile(r"\s(?:[a-z]+\s)?(?:day|week|month|quarter|half-year|year|figure|point|level|total|number|value|reading)s?\b|\s(?:for|in|of) (?:the|all|any|all the)(?: \w+)? (?:days?|weeks?|months?|quarters?|years?|period|table)\b|\s(?:since|on) record", re.I)
_COMMON = set("little great old new high low upper lower north south east west main central private public home general other adult under over royal saint long short big small first second day night evening morning weekend fresh local city town county world online total staff early late double single special free full part open green blue black white".split())
_KIN_STEMS = [{stem(x) for x in k} for k in _KIN]


def _nicknames(q: Cube, names: list, own: list) -> list[tuple]:
    """How people shorten a name: "Ashcombe branch" -> Ashcombe, "Wexcliffe Aquarium" -> the aquarium. Only where it can mean nothing else."""
    every = Counter(x for n, _k in names for x in set(re.findall(r"[a-z\d]+", n)))
    taken = {x for m in q.measures for x in re.findall(r"[a-z]+", m["name"].lower())} | {x for d in q.dims for x in re.findall(r"[a-z]+", d["name"].lower())} | {"total", "other", "others", "month", "year", "week", "quarter", "area", "team", "group", "services", "general", "days", "time", "site"}
    out = []
    for n, k in names:
        w = n.removeprefix("the ").split()
        if n.startswith("the "):
            out.append((n[4:], k, False))
        if re.match(r"\d+ [a-z]", n):          # 1 Town Circular
            out.append((n.split(" ", 1)[1], k, False))
            w = w[1:]
        if re.fullmatch(r"[a-z]+\d+|\d+[a-z]+", w[0]) and every[w[0]] == 1 and len(w) > 1:          # the X9 of "X9 Express"
            out.append((w[0], k, False))
        if (m := re.match(r"(\d+) ", n)) and every[m[1]] == 1:          # route 4, the number 4
            out += [(f"{x} {m[1]}", k, False) for x in (q.dims[k[0]]["name"].lower(), "route", "number", "no")]
        if len(w) < 2:
            continue
        if len(w[0]) >= 4 and w[0].isalpha() and w[0] not in _COMMON | taken and every[w[0]] == 1 and when.period(w[0]) is None and not any(p.search(w[0]) for p in own):          # "Biogas engine" -> biogas, "Glider launches" -> the gliders
            out.append((w[0], k, True))
        out += [(x, k, False) for x in re.split(r" and | & |, | / ", n) if x != n and len(x) >= 4 and x not in taken and all(every[y] == 1 for y in re.findall(r"[a-z\d]+", x) if len(y) > 2)]          # "Damp and mould" -> damp
        if len(w) > 2 and " and " not in n and all(every[y] == 1 for y in w[:-1]):
            out.append((" ".join(w[:-1]), k, False))
        short = " ".join(w[:-1]) if every[w[-1]] > 1 else w[-1]          # what the others have too is left out
        if any(p.search(short) for p in own):          # Larkmoss Rise is no rise
            continue
        if len(short) >= 4 and re.search(r"[a-z]{3}", short) and short not in taken and all(every[x] == 1 or len(x) < 4 for x in re.findall(r"[a-z\d]+", short)) and when.period(short) is None:
            out.append((short, k, True))
    return sorted(out, key=lambda x: -len(x[0]))


def _value(s: str) -> tuple[float, float]:
    """(value, step of the last digit)"""
    s = s.replace(",", "")
    return float(s), 10.0 ** -len(s.split(".")[1]) if "." in s else 1.0


class Checker:
    def __init__(self, q: Cube, w: Words):
        w = w.like(q.table)
        self.stems = [{stem(x) for x in re.findall(r"[a-z-]{3,}", m["name"].lower())} - {stem(x) for x in "total number the and over under for per not did out off with from time".split()} for m in q.measures]
        self.q, self.w = q, w
        self.re = {k: re.compile(w.texts[f"check.{k}"], re.I) for k in ("up", "down", "total", "average", "each_group", "yoy", "prev", "first", "about", "over", "under", "demote", "share", "gap_before", "gap_after", "to_after", "together", "low", "most", "cause", "claim", "whole_time")}
        self.near = w.texts.get("check.near", "after")
        if w.lang == "en" and q.dims:          # "all five attractions" are the total
            self.re["total"] = re.compile(self.re["total"].pattern + r"|\ball (?:of )?(?:the |our |its )?(?:[a-z]+ )?(?:" + "|".join(re.escape(w.plural(d["name"])) for d in q.dims) + r")\b", re.I)
        names = [(n, (d, g)) for d, dim in enumerate(q.dims) for g, n in enumerate(dim["groups"]) if n != "—" and (len(n) > (1 if not n.isdigit() else 3) or re.fullmatch(r"[\u4e00-\u9fff]", n))]
        self.names = sorted(((flat(n).lower(), k) for n, k in names), key=lambda x: -len(x[0]))
        self.nicknames = _nicknames(q, self.names, [self.re[k] for k in ("up", "down", "total", "share", "average")]) if w.lang == "en" else []
        self.weak = {(n, k) for n, k, shy in self.nicknames if shy and any(x == k and full.startswith(n) for full, x in self.names)}          # "the quarry" may be the company, not Quarry dust
        self.labels = sorted(((flat(w.period(k)).lower(), i) for i, k in enumerate(q.times)), key=lambda x: -len(x[0]))
        self.value = lru_cache(100_000)(lambda key: q.value(_thaw(key)))
        self.units = [base_unit(m["unit"]) for m in q.measures]
        own = {u for m in q.measures if (u := parts_of(m["unit"])[2]) and u[0].isalpha() and u.isascii()}
        self.own_units = re.compile(r"\s?(" + "|".join(re.escape(u) + ("" if len(u) < 4 else "?" if u.endswith("s") else "s?") for u in sorted(own, key=len, reverse=True)) + r")(?![a-z\d])", re.I) if own else None

    # -- reading -----------------------------------------------------------------------------------------------------------
    def groups_in(self, text: str, weak: bool = True) -> list[tuple[int, int, tuple]]:
        out, low = [], text.lower()
        for name, key, shy in [*((n, k, False) for n, k in self.names), *((n, k, shy) for n, k, shy in self.nicknames if weak or (n, k) not in self.weak)]:          # shy: "Close" of Tenter Close needs its capital, or "the" before it
            forms = [name] if not name.isascii() else [name, name[:-1] if name.endswith("s") and len(name) > 4 else name + "s"]
            if self.w.lang == "en":
                forms += [x for x in (self.w.singular(name), self.w.plural(name)) if x not in forms and name[-1:].isalpha()]          # lorry, lorries
                forms += [f.replace(" ", "-") for f in forms if " " in f]          # business-jet movements
                forms += [f.replace("&", "and") if "&" in f else f.replace(" and ", " & ") for f in forms if "&" in f or " and " in f]
            for form in forms:
                pattern = rf"(?<![\u4e00-\u9fff\u30a0-\u30ff]){form}(?![\u4e00-\u9fff\u30a0-\u30ff])" if len(form) == 1 else re.escape(form) if not form.isascii() else rf"(?<![a-z\d]){re.escape(form)}(?![a-z\d])" if self.w.lang == "en" else rf"(?<![a-z\d]){re.escape(form)}(?![a-z])"
                for m in re.finditer(pattern, low):
                    if not any(m.start() < b and a < m.end() for a, b, _k in out) and not (shy and text[m.start()].islower() and not re.search(r"\b(?:the|our|its|their|this) (?!whole|entire)(?:[a-z]+ )?$", low[:m.start()])):
                        out.append((m.start(), m.end(), key))
        return sorted(out)

    def _range(self, key: str) -> list[int] | None:
        """The periods of the table that lie in a named period; None when the table does not reach it."""
        q = self.q
        if not q.n:
            return None
        if q.grain in ("name", "quartername"):
            if key[0] in "MN":
                return [q.times.index(key)] * 2 if key in q.times else None
            if when.grain_of(key) == "month":
                return self._range(f"M{key[-2:]}")
            if when.grain_of(key) == "half" and q.n == 12:
                first = key[-1] == "1"
                return [0, 5] if first else [6, 11]
            return [0, q.n - 1] if when.grain_of(key) in ("year", "fiscal") else None
        if key in q.times:
            i = q.times.index(key)
            return [i, i]
        a, b = when.start(key), when.end(key)
        if q.grain == "week" and a and when.grain_of(key) in ("day", "week"):          # any day of the week names it
            return next(([i, i] for i, t in enumerate(q.times) if when.start(t) <= a < when.end(t)), None)
        if a is None:
            return None
        if q.grain in ("year", "fiscal") and when.grain_of(key) in ("year", "fiscal"):          # "2024" of a table in financial years
            i = next((i for i, t in enumerate(q.times) if t.removeprefix("FY") == key.removeprefix("FY")), None)
            return None if i is None else [i, i]
        inside = [i for i, t in enumerate(q.times) if when.start(t) >= a and (when.end(t) <= b or q.grain == "week" and when.start(t) < b)]
        return [inside[0], inside[-1]] if inside else None

    def _between(self, a, b) -> list[int] | None:
        """The periods of the table that fill the days from a to b exactly"""
        if a is None or b is None or not self.q.n or when.start(self.q.times[0]) is None:
            return None
        i = next((i for i, t in enumerate(self.q.times) if when.start(t) == a), None)
        j = next((j for j, t in enumerate(self.q.times) if when.end(t) == b), None)
        return [i, j] if i is not None and j is not None and i <= j else None

    def _same_months(self, text: str, out: list[dict], known: list[list[int]]) -> None:
        """"the same eleven months of 2025" is January to November 2025; "every August: 3,058 in 2025" is August 2025"""
        q = self.q
        for k, x in enumerate(out):
            if when.grain_of(x["key"]) not in ("year", "fiscal") or not q.cycle or not when.start(q.times[0]):
                continue
            first = when.start(x["key"])
            earlier = next((o["t"] for o in reversed(out[:k]) if o["t"] and o["t"] != x["t"]), None) or (known[0] if known else None)
            if k > 1 and out[k - 2]["t"] and out[k - 1]["t"] and _JOIN.match(text[out[k - 2]["b"]:out[k - 1]["a"]]):
                earlier = [out[k - 2]["t"][0], out[k - 1]["t"][1]]
            if earlier and re.search(r"\bsame (?:[a-z]+ )?(?:period|time|months?|quarters?|weeks?)(?: (?:of|in|during))? (?:the )?$", text[:x["a"]], re.I):
                was = when.start(q.times[earlier[0]])
                move = (first.year - was.year + (first.month > 1 and was.month < 4)) * q.cycle
                if earlier[0] + move >= 0 and earlier[1] + move < q.n:
                    x["t"] = [earlier[0] + move, earlier[1] + move]
            elif (named := next((o for o in reversed(out[:k]) if o.get("quarter")), None)) and q.grain == "quarter":
                x["also"] = self._range(f"{x['key']}-Q{named['quarter']}")
            elif (named := next((o for o in reversed(out[:k]) if o.get("name")), None)) and q.grain == "month":
                key = f"{first.year + (first.month > 1 and named['name'] < 4)}-{named['name']:02d}"
                x["also"] = self._range(key)

    def periods_in(self, text: str, before: str | None = None, known: list | tuple = ()) -> list[dict]:
        """[{a, b, t: [i, j] | None, key}] with "August" and "the previous November" put into the right year. ``before``: the period spoken of just now."""
        out, low = [], text.lower()
        found = when.mentions(low if self.w.lang != "en" else text)
        for m in re.finditer(r"上半年|下半年|上半期|下半期|上期|下期|first half|second half", low):
            if not any(a < m.end() and m.start() < b for a, b, _k in found):
                found.append((m.start(), m.end(), "HX1" if m.group()[0] in "上f" else "HX2"))
        for label, i in self.labels:          # the names that this language file gives to periods, in any language
            for m in re.finditer(re.escape(label), low):
                clash = [f for f in found if f[0] < m.end() and m.start() < f[1]]
                if not clash:
                    found.append((m.start(), m.end(), self.q.times[i]))
        found.sort()
        if self.w.lang == "en":
            found = self._years_ahead(text, found)
        if self.q.grain == "step":          # "Spring term 2026" before "2026"
            named = [(m.start(), m.end(), self.q.times[i]) for label, i in self.labels for m in re.finditer(rf"(?<![a-z\d]){re.escape(label)}(?![a-z\d])", low)]
            named = [x for x in named if not any(y != x and y[0] <= x[0] and x[1] <= y[1] for y in named)]
            found = sorted(named + [f for f in found if not any(f[0] < b and a < f[1] for a, b, _k in named)])
        context = before
        for a, b, key in found:
            raw = key
            shift = re.search(r"(前年度?|前の年度?|昨年度?|上年|去年)の?$|\b(?:the previous|the preceding|the prior)\s$", text[:a], re.I) or self.w.lang == "en" and re.match(rf",?\s(?:of )?{_YEAR_BACK}\b", text[b:], re.I)
            if key.startswith("HX"):
                year = context if context and when.grain_of(context) in ("year", "fiscal") else None
                y = year or (("FY" if self.q.grain == "month" and context and self.w.lang == "ja" else "") + (str(when.start(context).year) if context and when.start(context) else "2000"))
                key = f"{y}-H{key[-1]}"
            elif key[0] == "M" and self.q.grain != "name":
                key = self._which(key, context, out[-1] if out else None, text[out[-1]["b"]:a] if out else "")
            elif key[0] == "N" and self.q.grain != "quartername":          # "Q3": of the year spoken of, or the latest one
                fits = [t for t in self.q.times if t.endswith(f"-Q{key[1]}")] if self.q.grain == "quarter" else []
                key = next((t for t in reversed(fits) if context and when.start(context) and (when.start(t).year == when.start(context).year or t.split("-")[0] == context.split("-")[0])), fits[-1] if fits else f"{'FY' if self.q.n and self.q.times[0].startswith('FY') else ''}{when.start(self.q.times[-1]).year if self.q.n and when.start(self.q.times[-1]) else 2000}-Q{key[1]}")
            elif when.grain_of(key) == "dayname" or key[:2] in ("WD", "We"):
                key = self._which_day(key, context)
            if shift and context and when.start(key):
                key = self._year_back(key)
            context = key
            out.append({"a": a, "b": b, "key": key, "t": self._range(key), **({"name": int(key[5:7])} if raw[0] == "M" and when.grain_of(key) == "month" else {"quarter": raw[1]} if raw[0] == "N" else {})})
            if self.w.lang == "en" and _THAN.search(text[:a]):
                out[-1]["base"] = True
        if self.w.lang == "en" and self.q.n:
            self._same_months(text, out, known)
        joined = []
        for x, y in zip(out, out[1:]):
            if x["t"] is None and y["t"] is None and _JOIN.match(text[x["b"]:y["a"]]) and (whole := self._between(when.start(x["key"]), when.end(y["key"]))):          # "July to September 2026" in a table of quarters
                joined.append({"a": x["a"], "b": y["b"], "key": x["key"], "t": whole})
            between = re.fullmatch(r"\s*and\s*(?:the\s)?", text[x["b"]:y["a"]], re.I)
            if _JOIN.match(text[x["b"]:y["a"]]) and x["t"] and y["t"] and y["t"][1] >= x["t"][0] and (not between or re.search(r"\bbetween (?:the )?$", text[:x["a"]], re.I)):
                joined.append({"a": x["a"], "b": y["b"], "key": "", "t": [x["t"][0], y["t"][1]], "of": (x["t"], y["t"])})
        spans = [j for j in joined if re.search(r"[〜~–—-]|至", text[j["a"]:j["b"]]) and not re.fullmatch(r"[^–—]*\d[/-]\d\d (?:to|and|until) .*", text[j["a"]:j["b"]])]          # from January–August 2024 to January–August 2025: a pair of stretches
        for j in spans:
            j["span"] = True
            for x in out:
                if j["a"] <= x["a"] and x["b"] <= j["b"]:
                    x["inner"] = True
        units = sorted(spans + [x for x in out if x["t"] and not any(j["a"] <= x["a"] and x["b"] <= j["b"] for j in spans)], key=lambda p: p["a"])
        for x, y in zip(units, units[1:]):
            if spans and (x in spans or y in spans) and re.fullmatch(r"\s*(?:から|到|to)\s*", text[x["b"]:y["a"]]):
                joined.append({"a": x["a"], "b": y["b"], "key": "", "t": [min(x["t"][0], y["t"][0]), max(x["t"][1], y["t"][1])], "of": (x["t"], y["t"])})
        if self.w.lang == "en" and self.q.n:
            for j in spans:          # a stretch written with a dash is one period
                j["key"], j["base"] = next(x["key"] for x in out if x["b"] == j["b"]), bool(_THAN.search(text[:j["a"]]))
            joined += self._stretches(text, out + [j for j in joined if "of" not in j])
        for x in out:          # 「2025年8月までの6か月」, 「2025年9月からの6か月」, "the 6 months up to August 2025"
            m = re.match(r"\s*(?:の週|那一周)?(まで|から|起)[の的]?\s*(\d+)\s*(?:か月|個月|个月|日間|天|年|四半期|个季度|半期|週間|周)", text[x["b"]:])
            back = re.search(r"(截至)$", text[:x["a"]])
            n = 0
            if m:
                n, end = int(m[2]), m[1] == "まで"
            elif back and (z := re.match(r"(?:那一周)?的(\d+)", text[x["b"]:])):
                n, end = int(z[1]), True
            if n and x["t"]:
                t = [x["t"][1] - n + 1, x["t"][1]] if end else [x["t"][0], x["t"][0] + n - 1]
                if t[0] >= 0 and t[1] < self.q.n:
                    joined.append({"a": x["a"], "b": x["b"] + (m.end() if m else 0), "key": "", "t": t, "of": (x["t"], x["t"]), "run": n})
        if self.re["whole_time"].search(text) and self.q.n:
            m = self.re["whole_time"].search(text)
            joined.append({"a": m.start(), "b": m.end(), "key": "", "t": [0, self.q.n - 1], "of": ()})
        return sorted(out + joined, key=lambda p: (p["a"], p["b"]))

    @staticmethod
    def _years_ahead(text: str, found: list) -> list:
        """April to June 2025, May and June 2025: the year stands only behind the last month."""
        out = list(found)
        for i in range(len(out) - 2, -1, -1):
            b, key, c, after = *out[i][1:], out[i + 1][0], out[i + 1][2]
            if key[0] == "M" and when.grain_of(after) == "month" and re.fullmatch(r"\s*(?:,|to|and|or|until|–|-|through|versus|vs\.?)\s*", text[b:c]):
                y, m, late = int(after[:4]), int(key[1:]), int(after[5:7])
                out[i] = (out[i][0], b, f"{y - (m > late)}-{m:02d}")
        return out

    def _stretches(self, text: str, out: list[dict]) -> list[dict]:
        """the 6 months to March 2026, the first three months of 2026, over the five years, since April 2024"""
        q, found = self.q, []
        number = r"(\d+|" + "|".join(list(_COUNTS)[1:]) + ")"
        def size(n: str, unit: str) -> int:
            n, unit = int(n) if n.isdigit() else _COUNTS[n.lower()], unit.lower().rstrip("s")
            months = n * _SIZE.get((unit, "month"), 0) / {"quarter": 3, "half": 6, "year": 12, "fiscal": 12}.get(q.grain, 1e9)
            return n * _SIZE.get((unit, q.grain), 0) or (int(months) if months == int(months) else 0)
        for x in out:
            if not x["t"]:
                continue
            head, i, j = text[:x["a"]], x["t"][0], x["t"][1]
            if m := re.search(number + r"[ -](days?|weeks?|months?|quarters?|years?|half-years) (up to|to|ending|ended|from|beginning|starting)(?: and including| the end of| in| with)? (?:the )?$", head, re.I):
                n, start = size(m[1], m[2]), m[3].lower() in ("from", "beginning", "starting")
                if n:
                    x["inner"] = True
                    found.append((m.start(), x["b"], [i, i + n - 1] if start else [j - n + 1, j], n))
            elif m := re.search(r"\b(?:the )?(year|quarter) (?:up to|to|ending|ended)(?: the end of)? $", head, re.I):
                if n := size("1", m[1]):
                    x["inner"] = True
                    found.append((m.start(), x["b"], [j - n + 1, j], n))
            elif m := re.search(r"\b(first|last|final|opening|closing) (?:" + number + r" )?(days?|weeks?|months?|quarters?) of (?:the )?$", head, re.I):
                if n := size(m[2] or "1", m[3]):
                    x["inner"] = True
                    found.append((m.start(), x["b"], [i, i + n - 1] if m[1].lower() in ("first", "opening") else [j - n + 1, j], n))
            elif re.search(r"\bsince (?:the )?(?:start of |end of )?$", head, re.I) and j < q.n - 1:
                k = j - i + 1
                x["base"] = True
                found.append((x["a"], x["b"], [i, q.n - 1], (x["t"], [q.n - k, q.n - 1])))
        for m in re.finditer(r"\b(?:(?P<n>a|" + number[1:-1] + r") (?P<u>day|week|month|quarter|year)s? (?P<way>later|on|earlier|before)\b|(?:in )?the (?:following|next) (?P<next>day|week|month|quarter|year)\b(?! of))", text, re.I):
            before = next((x for x in reversed(out) if x["t"] and x["b"] <= m.start()), None)
            if before and (n := size("1" if not m["n"] or m["n"].lower() == "a" else m["n"], m["u"] or m["next"])) and (m["n"] or "").lower() + (m["way"] or "") not in ("aearlier", "abefore", "oneearlier"):          # "a year earlier" is read by check.yoy
                n *= -1 if (m["way"] or "") in ("earlier", "before") else 1
                found.append((m.start(), m.end(), [before["t"][0] + n, before["t"][1] + n], 0))
        for m in re.finditer(r"\b(?:over|across|in|during|for|of) (?:the|all|these|those|its) (?:last |past |whole )?" + number + r"[ -](days?|weeks?|months?|quarters?|years?)\b", text, re.I):
            if (n := size(m[1], m[2])) and n in (q.n, q.n + 1):
                found.append((m.start(), m.end(), [0, q.n - 1], n, windows(q)))
        return [{"a": a, "b": b, "key": "", "t": t, "of": ends[0] if ends else (t, t) if isinstance(n, int) else n, "base": bool(_THAN.search(text[:a])), **({"run": n} if n and isinstance(n, int) else {"direct": True} if n == 0 else {"since": True})} for a, b, t, n, *ends in found if t[0] >= 0 and t[1] < q.n]

    def _which_day(self, key: str, context: str | None) -> str:
        """3 August, w/c 14 December: of the year spoken of, or the latest one"""
        ends, part = key[:2] == "We", key[-5:]
        years = [when.start(context).year] if context and when.start(context) else []
        years += sorted({t.removeprefix("FY").removeprefix("W")[:4] for t in self.q.times if t[0] not in "MNT"}, reverse=True)
        for y in years:
            day = when.period(f"{y}-{part}")
            if day and (self._range(day) or key[0] == "W" and self._range(when.week_of(day, ends))):
                break
        else:
            day = when.period(f"{years[0] if years else 2000}-{part}")
        return day if key[0] == "D" or not day else when.week_of(day, ends)

    def _which(self, key: str, context: str | None, last: dict | None, between: str) -> str:
        """August: of the year spoken of, after the month before it when it is the end of a range, or the latest one."""
        m = int(key[1:])
        if last and re.match(r"M|\d{4}-\d\d$", last["key"] or "") and _JOIN.match(between) and when.start(last["key"]):
            y, m0 = int(last["key"][:4]), int(last["key"][5:7])
            return f"{y + (m < m0)}-{m:02d}"
        fits = [t for t in self.q.times if t[4:8] == f"-{m:02d}"]
        if context and when.start(context):
            g, y = when.grain_of(context), when.start(context).year
            key = f"{y + (g == 'fiscal' and m < 4)}-{m:02d}"
            if key in fits or not fits or g in ("year", "fiscal"):
                return key
        if not fits and self.q.grain in ("day", "week"):          # January of a table of weeks
            years = sorted({when.start(t).year for t in self.q.times}, reverse=True)
            return next((k for y in years if self._range(k := f"{y}-{m:02d}")), key)
        return fits[-1] if fits else key

    @staticmethod
    def _year_back(key: str) -> str:
        fy = "FY" if key.startswith("FY") else ""
        k = key.removeprefix("FY")
        return f"{fy}{int(k[:4]) - 1}{k[4:]}" if key[0] != "W" else key

    def measures_in(self, text: str) -> list[int]:
        """Which measures a sentence speaks of, the most clearly named first."""
        low, score = text.lower(), []
        if self.w.lang == "en":
            return self._measures_en(low)
        for i, m in enumerate(self.q.measures):
            name = flat(m["name"]).lower()
            if name.isascii():
                own = set(re.findall(r"[a-z]{4,}", name)) - {x for o in self.q.measures if o is not m for x in re.findall(r"[a-z]{4,}", o["name"].lower())}
                s = len(name) + 5 if name in low else max((min(len(x), 6) + 3 * (x in own) for x in re.findall(r"[a-z]{4,}", name) if x[:6] in low), default=0)
            else:
                s = len(name) + 5 if name in low else max((n for n in range(len(name), 1, -1) for k in range(len(name) - n + 1) if name[k:k + n] in low and not re.fullmatch(r"[数量率額合計平均年間\d]+", name[k:k + n])), default=0)
            score.append((s, -i))
        best = max(s for s, _ in score)
        return [-i for s, i in sorted(score, reverse=True) if s >= 2 and (s >= 7 or s == best)]

    def _measures_en(self, low: str) -> list[int]:
        """The column itself, else a word of its name (booked: bookings), else a word of the same kind (sales: turnover)"""
        said, score = {stem(x) for x in re.findall(r"[a-z-]{3,}", low)}, []
        for i, name in enumerate(self.stems):
            full = flat(self.q.measures[i]["name"]).lower()
            own = name - {x for j, o in enumerate(self.stems) if j != i for x in o}
            alike = lambda some: any(a == b or min(len(a), len(b)) >= 4 and (a.startswith(b) or b.startswith(a)) for a in some for b in said)          # noqa: E731
            score.append((30 + len(full) if re.search(rf"(?<![a-z]){re.escape(full)}(?![a-z])", low) else 10 if alike(own) else 6 if alike(name) else 3 if any({stem(x) for x in re.findall(r"[a-z-]{3,}", full)} & k and k & said - {"time"} for k in _KIN_STEMS) else 0, -i))
        best = max(s for s, _ in score)
        return [-i for s, i in sorted(score, reverse=True) if s and (s >= 10 or s == best)]

    def numbers_in(self, text: str, hidden: list[tuple[int, int]]) -> list[dict]:
        masked = list(text)
        for a, b in hidden:
            masked[a:b] = "\0" * (b - a)
        masked = "".join(masked)
        out = []
        for m in _TOKEN.finditer(masked):
            v, step = _value(m["n"])
            scale = 1.0
            if m["s1"]:
                v, step = v * 1e8, step * 1e8
                if m["n2"]:
                    v2, step = _value(m["n2"])
                    v, step = v + v2 * 1e4, step * 1e4
            elif m["s3"]:
                scale = _SCALE[m["s3"]]
                v, step = v * scale, step * scale
                if m["n3"]:
                    v2, step = _value(m["n3"])
                    v += v2
            elif m["s4"] or m["s5"]:
                scale = _SCALE[(m["s4"] or m["s5"]).lower()]
                v, step = v * scale, step * scale
            u, kind, cut = re.sub(r"\s+", " ", (m["u"] or "").lower()), "level", 0
            digits = m["n"].replace(",", "")
            if u in ("%", "percent", "per cent"):
                kind = "percent"
            elif u.startswith(("割", "成")):
                kind, v, step = "percent", v * 10 + int(m["bu"] or 0), 1 if m["bu"] else 10 * step
            elif re.match(r"points?$", u) and any(re.search(r"\bpoints?\b", x["name"], re.I) for x in self.q.measures):          # charge points
                u, cut = "", len(m["u"]) + 1
            elif re.match(r"ポイント|pt|pp$|个百分点|百分点|percentage|per ?cent points|points?$", u):
                kind = "points"
            elif u in ("倍", "times", "x", "fold", "-fold") or not u and re.search(r"multiplied by\s$", text[:m.start()]):
                kind = "times" if u != "times" or v <= 50 and not re.match(r" (?:in any|in one|in a (?!row)|a|per|each|every) ?(?:single |full )?(?:day|week|month|quarter|year)", text[m.end():]) or re.match(r" (?:the|as|that|what|more|higher)\b", text[m.end():]) else "level"          # "cancelled 1,321 times"
                u = "" if kind == "level" else u
            elif u in ("位", "番目", "st", "nd", "rd", "th"):
                kind = "rank"
            elif re.match(r"(?:か|カ|ヶ|ケ|箇|个)月|months?|四半期|quarters?|年間|年連続|年$|years?|weeks?|週間|周|日間|days?", u):
                kind = "run"
            elif u in ("つ", "か所", "カ所"):
                kind = "count"
            if kind == "level" and re.search(r"第$", text[:m.start()]) and u != "円":
                kind = "rank"
            end = m.end() - cut if m["u"] or not text[m.start():m.end()].endswith(" ") else m.end() - 1
            if m["cur"]:
                u = m["cur"].strip()
            elif kind in ("level", "run") and self.own_units and (own := self.own_units.match(text, m.end() - len(m["u"] or "") if m["u"] else end)) and len(own[1]) >= len(u):          # the unit of the table itself: loaves, appointments
                u, end, kind = own[1].lower(), own.end(), "level"
            sign = {"+": 1, "-": -1, "−": -1, "▲": -1, "△": -1}.get(m["sign"] or "", 0)
            en, around = self.w.lang == "en", text[:m.start()]
            over, under = (bool(self.re[k].match(text[end:end + (16 if en else 8)])) or en and bool(p.search(around)) for k, p in (("over", _OVER), ("under", _UNDER)))
            if (self.re["about"].search(around if en else around[-7:]) or en and (over or under)) and "." not in digits and kind in ("level", "percent"):
                zeros = len(digits) - len(digits.rstrip("0"))
                if not (en and kind == "percent" and (over or under)):          # "just over 60%" is not 69%
                    step = max(step, step * 10 ** (min(zeros, len(digits) - 1) if en else zeros))
            elif en and kind == "level" and digits.isdigit() and len(digits) >= 4 and digits.endswith("00"):          # £28,800 for £28,808: rounded, by less than one per cent
                zeros = len(digits) - len(digits.rstrip("0"))
                step *= next((10 ** z for z in range(zeros, 0, -1) if 10 ** z * .5 <= .01 * int(digits)), 1)
            out.append({"a": m.start(), "b": end, "text": text[m.start():end], "v": v, "step": step, "kind": kind, "unit": base_unit(u)[0] if kind == "level" and u else "", "ufactor": base_unit(u)[1] if kind == "level" and u else 1.0, "sign": sign,
                        "over": over, "under": under})
        for m in _WORDY.finditer(masked):
            if any(x["a"] < m.end() and m.start() < x["b"] for x in out) or m["part"] and m["part"].lower() == "quarter" and re.search(r"\d\S*\s(?:[a-z]+\s){0,2}$", text[:m.start()]):          # 17,000 a quarter
                continue
            en = self.w.lang == "en"
            base = {"a": m.start(), "b": m.end(), "text": m.group(), "unit": "", "ufactor": 1.0, "sign": 0, "over": en and bool(_OVER.search(text[:m.start()])), "under": en and bool(_UNDER.search(text[:m.start()]))}
            if m["half"]:
                out.append({**base, "v": 50, "step": 10, "kind": "percent", "sign": -1 if m["half"].lower() in ("半減", "halved") else 0})
            elif m["two"]:
                out.append({**base, "v": 2, "step": .4, "kind": "times"})
            elif m["three"] or m["four"]:
                out.append({**base, "v": 3 if m["three"] else 4, "step": .6, "kind": "times"})
            elif m["part"]:
                v = _PART[m["part"].lower()] * _COUNTS.get(m["many"].lower(), 1)
                out.append({**base, "v": v, "step": max(3, min(10, v * .24)), "kind": "percent"})
            elif m["of"]:          # one in four, three pounds in every ten
                v = _COUNTS[m["of"].lower()] / _COUNTS[m["all"].lower()] * 100
                out.append({**base, "v": v, "step": max(4, min(10, v * .24)), "kind": "percent"})
            elif m["word"]:
                out.append({**base, "v": _COUNTS[m["word"].lower()], "step": 1, "kind": "times"})
            elif m["ord"]:
                out.append({**base, "v": 2 + ["second", "third", "fourth", "fifth"].index(m["ord"].lower()), "step": 1, "kind": "rank"})
            else:
                k = m["k"]
                v = _KANJI[k] if len(k) == 1 else 10 + _KANJI[k[1]] if k[0] == "十" else _KANJI[k[0]] * 10
                u = m["ku"]
                out.append({**base, "v": v * (10 if u in "割成" else 1), "step": 10 if u in "割成" else 1, "kind": "percent" if u in "割成" else "times" if u == "倍" else "rank" if u == "位" else "run"})
        return sorted(out, key=lambda x: x["a"])

    # -- judging -------------------------------------------------------------------------------------------------------------
    def check(self, text: str, facts: list[dict] | None = None, subject: list | None = None, heading: str = "") -> dict:
        """{"numbers": [{a, b, text, status, x?, right?, whose?}], "causes": [{a, b}]}"""
        low, out = flat(text), []
        carry = {"groups": [tuple(s) for s in subject or []], "periods": [], "key": None, "measures": []}
        if heading and heading != text:
            head = flat(heading)
            carry["groups"] = [k for _a, _b, k in self.groups_in(head)] or carry["groups"]
            carry["periods"] = [p["t"] for p in self.periods_in(head) if p["t"]]
            carry["measures"] = self.measures_in(head)
        start = 0
        for end in [m.end() for m in _END.finditer(low)] + [len(low)]:
            if end > start:
                out += self._sentence(low[start:end], start, carry, facts or [])
                start = end
        for n in out:
            n["text"] = text[n["a"]:n["b"]]
            if n.get("right") == n["text"]:          # the number is right, but not as it is said
                del n["right"]
            if n.get("right") and (word := re.search(r"(?<=\d) (?!million|billion|thousand|per ?cent|percentage)[a-z]+$", n["text"])) and n["right"][-1:].isdigit():          # "17,861 visitors" becomes "7,814 visitors"
                n["right"] += word.group()
        causes = [m for m in self.re["cause"].finditer(low) if self.w.lang != "en" or not re.search(r"\b(?:not|never|cannot)\b[^.;]{0,40}$|n['’]t\b[^.;]{0,40}$", low[:m.start()], re.I)]          # "this does not prove that one causes the other"
        if self.w.lang == "en" and causes:          # "driven by Wexcliffe": a branch of the table is no reason, only a part of the sum
            named = self.groups_in(low)
            causes = [m for m in causes if not any(g[0] >= m.end() and re.fullmatch(r"\s(?:the )?" if re.search(r"\b(?:to|of|by)$", m.group(), re.I) else r"\sby (?:the )?", low[m.end():g[0]], re.I) for g in named)]
        return {"numbers": out, "causes": [{"a": m.start(), "b": m.end()} for m in causes]}

    def _sentence(self, s: str, offset: int, carry: dict, facts: list[dict]) -> list[dict]:
        groups = self.groups_in(s)
        periods = self.periods_in(s, carry["key"], carry["periods"])
        measures = self.measures_in(s)
        hidden = [(a, b) for a, b, _k in groups] + [(p["a"], p["b"]) for p in periods if p["key"]]
        hidden += [m.span() for m in re.finditer(r"\b\d{1,2}(?:[.:]\d{2})?\s?[ap]\.?m\b\.?|\b(?:under|over)[- ]?\d+s\b|\bper \d[\d,]*\b|(?<!\d)1\s?\S{1,6}(?:あたり|当たり|につき)|每1\S{1,4}|\b100\s?squares|上位\s?\d+\s?(?:つ|位|か所|店|人|件|社|校)?|(?<!\d)前\s?\d+名|\btop \d+|(?<![£$€\d,.])(?:19|20)\d{2}(?![\d,.]\d|\d)(?:年度?)?", s, re.I)]
        out = []
        if self.w.lang == "en":          # "the 4 weeks from 5 January": the day alone says nothing
            periods = [p for p in periods if not p.get("inner")]
        ctx = {"s": s, "groups": groups, "periods": periods, "measures": measures or carry["measures"], "named": bool(measures), "carry": carry, "facts": facts}
        numbers = self.numbers_in(s, hidden)
        for i, n in enumerate(numbers):
            out.append(self._judge(n, {**ctx, "numbers": numbers, "i": i}))
            ctx["just"] = out[-1].get("m", ctx.get("just"))
        ctx["carried"] = [list(t) for t in carry["periods"]]
        if groups:
            carry["groups"] = [k for _a, _b, k in groups]
        elif self.re["total"].search(s):
            carry["groups"] = []
        known = [p for p in periods if p["t"]]
        if known:
            carry["periods"], carry["spoken"] = [p["t"] for p in known], True
            keyed = [p for p in periods if p["key"]]
            carry["key"] = keyed[-1]["key"] if keyed else carry["key"]
        if measures:
            carry["measures"] = measures
        if self.w.lang == "en":
            out += self._tops(ctx)
        return [{**n, "a": n["a"] + offset, "b": n["b"] + offset} for n in out]

    def _tops(self, ctx: dict) -> list[dict]:
        """"Dunmere had the highest sales", "the busiest month was June 2025": is it? Only said to be wrong where one group or one period is clearly meant."""
        q, s, out = self.q, ctx["s"], []
        for m in _TOP.finditer(s):
            if m["no"] or _TOP_OTHER.search(m["tail"]) or self.re["average"].search(s) or _TOP_OTHER.search(s[max(0, m.start() - 25):m.start()]):
                continue
            pick = max if m["hi"] else min
            what = (ctx["measures"] or [q.main])[:1]
            known = [p["t"] for p in ctx["periods"] if p["t"] and p["key"]]
            if _TOP_TIME.match(m["tail"]):          # one period among all the others of the same length
                groups = {k for _a, _b, k in ctx["groups"]}
                if len(known) != 1 or len(groups) > 1 or not q.n:
                    continue
                t, d = known[0], {str(k): [g] for k, g in groups}
                size = t[1] - t[0] + 1
                all_ = [[i, i + size - 1] for i in range(t[0] % size, q.n - size + 1, size)]
                values = [(v, u) for u in all_ if (v := q.value(val(what[0], u, d))) is not None]
                mine = q.value(val(what[0], t, d))
                if len(values) > 1 and mine is not None and mine != pick(v for v, _u in values):
                    out.append((m, self.w.span(q.times, pick(values)[1])))
                continue
            before, after = [g for g in ctx["groups"] if g[1] <= m.start()], [g for g in ctx["groups"] if g[0] >= m.end()]
            clear = re.search(r"\b(?:had|has|have|with|is|was|were|are|remain(?:s|ed)?|saw|recorded|reached|as) (?:by far |still |once again |again )?(?:the|our|its)\s$", s[:m.start()], re.I) and re.search(r"^\s(?:of |in )?(?:" + "|".join([*(re.escape(q.dims[d]["name"].lower()) for d in range(len(q.dims))), *(re.escape(x["name"].lower()) for x in q.measures), "branch", "shop", "site", "of all", "of the"]) + r")|^\s*$", m["tail"], re.I)
            group = None if not clear else before[-1] if before else after[0] if after and len(s[m.end():after[0][0]].split()) <= 6 else None
            if not group or _WITHOUT.search(s) or len(before) > 1:
                continue
            d, g = group[2]
            spans = known[:1] or ctx["carried"][-1:] or ([windows(q)[1], [q.n - 1, q.n - 1], [0, q.n - 1]] if q.n else [None])
            firsts = []
            for t in spans:
                values = [(v, i) for i in range(len(q.dims[d]["groups"])) if (v := q.value(val(what[0], t, {str(d): [i]}))) is not None]
                mine = next((v for v, i in values if i == g), None)
                firsts.append(None if mine is None or not values or mine == pick(v for v, _i in values) else pick(values)[1])
            if all(x is not None for x in firsts):
                out.append((m, q.dims[d]["groups"][firsts[0]]))
        return [{"a": m.start("word"), "b": m.end("word"), "text": m["word"], "status": "top", "whose": whose} for m, whose in out]

    def _clause(self, s: str, n: dict) -> tuple[int, int]:
        cut = [m.end() for m in re.finditer(r"[、;；]|,(?!\d{3})" if self.w.lang != "en" else r";|:\s| [–—-] |,? (?=while |whereas |although |though )|, (?=and |but |with |up |down |against |or |making |more |less |compared |followed )", s, re.I)]
        return max([0, *(c for c in cut if c <= n["a"])]), min([len(s), *(c for c in cut if c >= n["b"])])

    def _judge(self, n: dict, ctx: dict) -> dict:
        s = ctx["s"]
        if not ctx["named"] and ctx["carry"].get("used") is not None and not n["unit"]:
            ctx = {**ctx, "measures": [ctx["carry"]["used"]]}
        shown = {"a": n["a"], "b": n["b"], "text": n["text"]}
        if n["kind"] == "level" and not n["unit"] and n["v"] < 1.001 and (r := next((x for x in ctx["facts"] if x["op"] == "r"), None)) and abs(self.value(_freeze(r)) - n["v"] * (n["sign"] or 1)) <= n["step"] * .5 + 1e-9:
            return {**shown, "status": "ok", "x": r, "m": r["m"], "kind": "r"}
        if n["kind"] == "level" and not n["unit"] and n["v"] <= 1 and not ctx["groups"] and not ctx["periods"] and not any(x["op"] == "n" for x in ctx["facts"]):
            return {**shown, "status": "skip"}
        a, b = self._clause(s, n)
        way = n["sign"] or self._way(s, a, b, n)
        subjects = self._subjects(ctx, n, a, b)
        ranges = self._ranges(ctx, n)
        tried = self._candidates(n, ctx, subjects, ranges, (a, b))
        good = self._match(n, tried, way, ctx, subjects, ranges)
        if good:
            ctx["carry"]["used"] = good["m"]
            if self.w.lang == "en" and self._open(n, good, way, ctx, s[a:b]):
                return {**shown, "status": "unsure"}
            if self.w.lang == "en" and self._against(n, good, ctx):
                other = [f for f in tried if f[0] != good["x"]]          # the same number may also be that of another year
                if not (again := self._match(n, other, way, None, None, None)) or self._against(n, again, ctx):
                    return {**shown, "status": "direction", "x": good["x"]}
                good = again
            return {**shown, "status": "ok", **good}
        if self.w.lang == "en" and len(plain := self.groups_in(s, weak=False)) < len(ctx["groups"]):
            again = {**ctx, "groups": plain}
            whom = self._subjects(again, n, a, b)
            if good := self._match(n, self._candidates(n, again, whom, ranges, (a, b)), way, again, whom, ranges):
                ctx["carry"]["used"] = good["m"]
                return {**shown, "status": "ok", **good}
        found = {**shown, **self._why(n, ctx, tried, way, subjects, ranges, (a, b))}
        if self.w.lang == "en" and not self._clear(found["status"], n, ctx):
            return {**shown, "status": "unsure", **({"whose": found["whose"]} if "whose" in found else {})}
        return found

    def _open(self, n: dict, good: dict, way: int, ctx: dict, clause: str) -> bool:
        """The size fits, but the sentence says something that nobody can compare: "7.0% rosier than in April", "lighter than in 2013" of a table that starts in 2014."""
        change = good["kind"] in ("pct", "diff", "times")
        if good["kind"] in ("pct", "diff") and not way and not _NEUTRAL.search(clause):
            return True
        outside = [p for p in ctx["periods"] if p["key"] and p["t"] is None]
        return bool(outside) and (change or any(p.get("name") or p.get("quarter") for p in ctx["periods"] if p["t"]))

    def _against(self, n: dict, good: dict, ctx: dict) -> bool:
        """"rose from 185,500 tonnes to 153,700", "climbed to 37%" after more than that in every year before: every number is right, and the verb is not."""
        q, s, x = self.q, ctx["s"], good["x"]
        verb = _TO.search(s[:n["a"]])
        spans = [y.get("t") for y in leaves(x)]
        if not verb or good["kind"] not in ("level", "share") or not q.n or not spans[0] or any(t != spans[0] for t in spans):
            return False
        way = 1 if self.re["up"].search(verb["verb"]) else -1 if self.re["down"].search(verb["verb"]) else 0
        now, (a, b) = self.value(_freeze(x)), spans[0]
        if not way or now is None:
            return False
        named = [p["t"] for p in ctx["periods"] if p["t"] and p["key"] and p["t"][1] < a]          # "rose from … in 2017/18 to …"
        size = b - a + 1
        bases = named[-1:] if re.search(r"\bfrom\b", s[:n["a"]]) and named else [[k, k + size - 1] for k in range(a - size + 1)]          # without a "from": against everything before it
        moved = lambda y, t: {k: moved(v, t) if isinstance(v, dict) and k in ("a", "b") else t if k == "t" else v for k, v in y.items()}          # noqa: E731
        then = [v for t in bases if t[0] >= 0 and t[1] < a and (v := self.value(_freeze(moved(x, t)))) is not None]
        return bool(then) and all((now - v) * way < 0 for v in then)

    def _clear(self, status: str, n: dict, ctx: dict) -> bool:
        """Does the sentence say plainly whose number it is, from when, and of what? Only then can the program call it wrong."""
        q, s, carry = self.q, ctx["s"], ctx["carry"]
        who = bool(ctx["groups"]) or any(not re.search(r"\bof (?:the |all )?$", s[:m.start()], re.I) for m in self.re["total"].finditer(s)) or not q.dims
        who = who or bool(re.match(r"\s*(?:[^,]{0,40}, )?(?:the |our )?(?:number of |figure for )?(?:" + "|".join(re.escape(flat(m["name"]).lower()) for m in q.measures) + r")\b(?! (?:at|for|in|of|from) (?!\d|january|february|march|april|may|june|july|august|september|october|november|december|q[1-4]))", s, re.I))          # "Visitors came to …": all of them
        pair = next((x for x in ctx["numbers"] if x is not n and x["kind"] == n["kind"] and re.fullmatch(r"(?:\s[a-z-]+){0,3}\s(?:against|to|versus|as opposed to|compared (?:with|to))\s(?:just |only )?", s[min(x["b"], n["b"]):max(x["a"], n["a"])], re.I)), None)
        if pair and len(ctx["groups"]) == 1 and len([p for p in ctx["periods"] if p["key"]]) < 2 and not re.search(r"\bfrom\s$", s[:min(pair["a"], n["a"])]):          # "overtook the bins, with £6.2m against £5.7m": who is the other one?
            return False
        time = bool([p for p in ctx["periods"] if p["t"]]) or not q.n
        if status in ("direction", "unit"):
            return who or bool(carry["groups"])
        if _VAGUE.search(s) or re.search(r"\b(?:together|combined|between them)\b", s, re.I) and len(ctx["groups"]) < 2:
            return False
        if ctx["groups"] and (turn := re.search(r", we\b", s)) and max(g[1] for g in ctx["groups"]) <= turn.start() < n["a"]:          # "With so little from the engine, we had to buy in …": no longer the engine
            return False
        if status == "subject":
            return who
        if status == "period":
            return time and (who or bool(carry["groups"]))
        what = ctx["named"] or len([m for m in q.measures if not m["count"]]) == 1 or n["kind"] == "level" and n["unit"] and sum(u[0] == n["unit"] for u in self.units) == 1
        outside = [p for p in ctx["periods"] if p["key"] and p["t"] is None]          # a day of a table by months, a year before the first
        return who and time and what and not outside

    def _why(self, n: dict, ctx: dict, tried: list, way: int, subjects: dict, ranges: dict, clause: tuple[int, int]) -> dict:
        """The other direction, another group, another period, another unit?"""
        if way and (x := self._match(n, tried, 0, ctx, subjects, ranges)):
            return {"status": "direction", "x": x["x"]}
        everyone = [None, *({d: [g]} for d in range(len(self.q.dims)) for g in range(min(60, len(self.q.dims[d]["groups"]))))]
        right = self._right(n, tried, way)
        for other in everyone:
            if other in subjects["sets"]:
                continue
            x = self._match(n, self._candidates(n, ctx, {**subjects, "sets": [other]}, ranges, clause, narrow=True), way, None, None, None)
            if x:
                d, g = next(((d, g[0]) for d, g in other.items()), (None, None)) if other else (None, None)
                return {"status": "subject", "whose": self.q.dims[d]["groups"][g] if d is not None else self.w("story.whole"), **right}
        if self.q.n:
            for t in self._other_ranges(ranges):
                x = self._match(n, self._candidates(n, ctx, subjects, {"focus": [t], "all": [t], "implied": False, "whole": ranges["whole"]}, clause, narrow=True), way, None, None, None)
                if x:
                    return {"status": "period", "whose": self.w.span(self.q.times, t), **right}
        if n["kind"] in ("percent", "points"):
            other = {**n, "kind": "points" if n["kind"] == "percent" else "percent"}
            if x := self._match(other, self._candidates(other, ctx, subjects, ranges, clause), way, None, None, None):
                return {"status": "unit", **right}
        if n["kind"] == "level":
            for f in (10, 100, 1000, 1e4, .1, .01, .001, 1e-4):
                other = {**n, "v": n["v"] * f, "step": n["step"] * f}
                if x := self._match(other, tried, way, None, None, None):
                    return {"status": "unit", **self._told(x)}
        return {"status": "value", **right}

    def _way(self, s: str, a: int, b: int, n: dict) -> int:
        """Up or down: the word of direction that is nearest to the number, inside its clause."""
        if self.w.lang == "en" and (way := self._way_en(s, a, b, n)) is not None:
            return way
        best = (99, 0)
        for sign, key in ((1, "up"), (-1, "down")):
            for m in self.re[key].finditer(s, a, b):
                if self.re["most"].search(s[max(0, m.start() - 4):m.start()] + "\0"):
                    continue
                gap = m.start() - n["b"] if m.start() >= n["b"] else (n["a"] - m.end()) + (6 if self.near == "after" else 0)
                between = s[n["b"]:m.start()] if m.start() >= n["b"] else s[m.end():n["a"]]
                if gap <= 16 and not re.search(r"\d", between) and gap < best[0]:
                    best = (gap, sign)
        return best[1]

    def _way_en(self, s: str, a: int, b: int, n: dict) -> int | None:
        """fell by more than 12%, a drop of 12%, 12% fewer, a 12% year-on-year rise. "more than" and "over" in front of a number are no direction."""
        head, tail = re.sub(rf"(?:\b{_QUALIFIER}\s+)+$", "", s[a:n["a"]], flags=re.I), s[n["b"]:b]
        for sign, key in ((1, "up"), (-1, "down")):
            if any(m.end() >= len(head) - 1 or re.fullmatch(r"\s\w+ly\s?|\s(?:in total|overall|again|back|further|year on year|on year)\s?", head[m.end():]) for m in self.re[key].finditer(head)):
                return sign
        for sign, key in ((1, "up"), (-1, "down")):
            if any(re.fullmatch(r"\s?(?:[a-z-]+\s){0,2}", tail[:m.start()], re.I) and not re.search(r"\b(?:of|to|in|and|for|at|from)\b", tail[:m.start()], re.I) for m in self.re[key].finditer(tail)):
                return sign
        return None

    def _subjects(self, ctx: dict, n: dict, a: int, b: int) -> dict:
        """The groups a number may belong to: the one that governs it, not simply any that is mentioned."""
        s, groups = ctx["s"], ctx["groups"]
        total = [m.start() for m in self.re["total"].finditer(s) if not (self.w.lang == "en" and groups and self._own_total(s, m, groups))]
        sets: list[dict | None] = []
        if not groups:
            carried = ctx["carry"]["groups"]
            if total:          # "that is 61.7% of the total" is still about the group of the sentence before
                return {"sets": [None, *({d: [g]} for d, g in carried if n["kind"] == "percent")], "all": carried if n["kind"] == "percent" else [], "pairs": []}
            whole = {}
            for d, g in carried:
                whole.setdefault(d, [g])
            sets = [whole] if whole else []
            sets += [{d: [g]} for d, g in carried if {d: [g]} not in sets] + [None]
            return {"sets": sets, "all": carried, "pairs": carried}
        if self.w.lang == "en" and (own := next((g for g in groups if re.fullmatch(r"(?:['’]s)?\s?[(:]\s?|\s", s[g[1]:n["a"]])), None)):          # "beat Dunmere (£140,000)"
            groups = [own]
        plain = [(x, y, k) for x, y, k in groups if not self.re["demote"].match(s[y:]) and not re.search(r"比$", s[:x]) and not (self.w.lang == "en" and (_THAN.search(s[:x]) or re.search(r"\b(?:over|for|of|at) (?:the )?$", s[:x]) and re.search(r"\bthan\b[^,;]*$", s[:x])))] or groups
        inside = [g for g in plain if a <= g[0] < b]
        before = [g for g in inside if g[1] <= n["a"]]
        order = self._in_order(ctx, n) or next((g for g in groups if g[0] >= n["b"] and re.match(r"^\s*(?:[a-z\d]+\s){0,2}(?:for|at|of|from|by|in|to)\s(?:the\s)?$", s[n["b"]:g[0]], re.I) and not (self.w.lang == "en" and re.search(r"\d", s[n["b"]:g[0]]))), None)
        if order:
            lead = order
        elif before:
            lead = before[-1]
        elif [g for g in inside if g[0] >= n["b"]] and not [g for g in plain if g[1] <= n["a"]]:
            lead = next(g for g in inside if g[0] >= n["b"])
            if self.w.lang == "en" and ("," in s[n["b"]:lead[0]] or len(s[n["b"]:lead[0]].split()) > 5):          # "a profit of £277,100, a third of it at Quillbury"
                sets.append(None)
        else:
            earlier = [g for g in plain if g[1] <= n["a"]]
            topic = [g for g in earlier if re.match(r"[^、,。]{0,14}?(?:は|が)", s[g[1]:])] if self.w.lang == "ja" else []
            lead = (topic or earlier or plain)[-1 if earlier else 0]
            if not earlier:          # "visitors fell by 6.3%; the aquarium …": the group only comes in the next thought
                sets.append(None)
        k = lead[2]
        rest = {}
        for x, y, (d, g) in groups:          # the group of another column that stands with it: roofing jobs at Mallard Court
            if d != k[0] and (y <= n["a"] or lead[0] > n["b"]):
                rest[d] = [g]
        if rest:
            sets.append({k[0]: [k[1]], **rest})
        sets.append({k[0]: [k[1]]})
        near_total = [t for t in total if a <= t < b]
        if near_total and (not before or max(near_total) > before[-1][0] or n["kind"] != "level"):          # "the total" in the same clause
            sets.append(None) if before and max(near_total) < before[-1][0] else sets.insert(0, None)
        elif not before and [t for t in total if t < n["a"]] and not [g for g in plain if g[1] <= n["a"] and g[0] > max(t for t in total if t < n["a"])]:
            sets.insert(0, None)
        if self.re["together"].search(s) and len(groups) > 1:
            same = [g for _x, _y, (d, g) in groups if d == k[0]]
            if len(set(same)) > 1:
                sets.insert(0, {k[0]: sorted(set(same))})
        if self.w.lang == "en":
            sets = self._unions(s, groups, k, n, ctx, sets)
        return {"sets": sets, "all": [k for _a, _b, k in groups], "pairs": [k for _a, _b, k in groups], "lead": k}

    @staticmethod
    def _own_total(s: str, m: re.Match, groups: list) -> bool:
        """"Total visitors at the aquarium", "Dunmere sold £140,000 in total", "Dunmere's sales totalled …" are not the total of all."""
        return bool(re.match(r"totall?ed", m.group(), re.I) or re.search(r"\b(?:in|a)\s$", s[:m.start()], re.I)) and any(g[1] <= m.start() or g[0] >= m.end() for g in groups) \
            or any(g[0] >= m.end() and re.fullmatch(r"(?:\s[a-z-]+){0,3}\s(?:at|for|in|of|from)\s(?:the\s)?", s[m.end():g[0]], re.I) for g in groups)

    def _unions(self, s: str, groups: list, lead: tuple, n: dict, ctx: dict, sets: list) -> list:
        """"gas and electricity took 57%" speaks of both together; "without Dunmere, sales fell" of all the others."""
        if _WITHOUT.search(s):
            d, g = lead
            sets = [{d: [x for x in range(len(self.q.dims[d]["groups"])) if x != g]}, *sets]
        run = []
        for g in groups:
            if g[2][0] == lead[0]:
                if run and re.fullmatch(r"\s*(?:,|and|&|plus|, and|, plus)\s*(?:the\s)?", s[run[-1][1]:g[0]], re.I):
                    run.append(g)
                elif lead not in [x[2] for x in run]:
                    run = [g]
        same = [x for x in ctx["numbers"] if x["kind"] == n["kind"]]
        if len(run) > 1 and lead in [x[2] for x in run] and re.search(r"\band\b|&|\bplus\b", s[run[0][1]:run[-1][0]], re.I) and not _THAN.search(s[:run[0][0]]) and len(same) < len(run) + 1 and not re.search(r"\b(?:both|each|either|neither|respectively|between)\b", s, re.I) and not (len(same) == len(run) and re.fullmatch(r"\s*(?:,|and|to)\s*", s[same[0]["b"]:same[1]["a"]], re.I)):
            every = sorted({x[2][1] for x in run})
            sets = [{lead[0]: every}, *(x for x in sets if x is None or len(x) != 1 or lead[0] not in x)]
        return sets

    def _in_order(self, ctx: dict, n: dict) -> tuple | None:
        """"Ashcombe, Dunmere and Wexcliffe had 12, 10 and 8 respectively": the third number belongs to the third name. "A overtook B, with 12 against 10" too."""
        if self.w.lang == "en" and len(ctx["groups"]) >= 2 and n["kind"] in ("level", "percent"):
            same, s = [x for x in ctx["numbers"] if x["kind"] == n["kind"]], ctx["s"]
            for x, y in zip(same, same[1:]):
                names = list({k: g for g in ctx["groups"] if g[1] <= x["a"] for k in [g[2]]}.values())
                if n in (x, y) and len(names) >= 2 and not any(x["b"] <= g[0] < y["a"] for g in ctx["groups"]) and re.fullmatch(r"(?:,?\s[a-z-]+){0,3},?\s(?:against|to|versus|compared (?:with|to)|as opposed to|ahead of)\s(?:just |only |about |the )*(?:[a-z]+\s)?", s[x["b"]:y["a"]], re.I) \
                        and not re.search(r"\bfrom\s(?:\w+\s)?$", s[:x["a"]]) and not any(y["b"] <= g[0] for g in ctx["groups"]) and not any(p["a"] >= x["b"] and p["b"] <= y["a"] for p in ctx["periods"]):
                    return names[-2:][n is y]
        if not re.search(r"順に|それぞれ|respectively|分别|依次", ctx["s"]):
            return None
        same = [x for x in ctx["numbers"] if x["kind"] == n["kind"]]
        return ctx["groups"][same.index(n)] if len(same) == len(ctx["groups"]) else None

    def _ranges(self, ctx: dict, n: dict) -> dict:
        """focus: what the number is about; all: everything that may be compared; base words are kept apart."""
        q, s, periods = self.q, ctx["s"], [p for p in ctx["periods"] if p["t"]]
        if not q.n:
            return {"focus": [None], "all": [None], "implied": False, "whole": None}
        whole = [0, q.n - 1]
        a, b = self._clause(s, n)
        if self.w.lang == "en" and periods and not (len(ctx["numbers"]) == 2 and re.search(r"\bthan\b.*:", s)) and all(p.get("base") or p.get("since") for p in periods):          # "12% higher than in 2023/24": only the other side is named
            A, B = windows(q)
            focus = [t for t in ctx["carry"]["periods"] if t not in [p["t"] for p in periods]] or _once([[q.n - 1, q.n - 1], B, *([p["of"][1] for p in periods if p.get("since")])])
            return {"focus": focus + [p["t"] for p in periods], "all": _once([p["t"] for p in periods] + focus), "implied": False, "whole": whole}
        same = [x for x in ctx["numbers"] if x["kind"] == n["kind"] and n["kind"] in ("level", "percent")]
        ahead = [p for p in periods if p["key"] and p["b"] <= n["a"]]
        if self.w.lang == "en" and len(same) == 2 and len(ahead) == 2 and re.fullmatch(r"(?:\s[a-z]+){0,3}\s(?:against|to|as opposed to|versus|compared (?:with|to))\s(?:just |only )?", s[same[0]["b"]:same[1]["a"]], re.I) and same[0]["a"] >= ahead[1]["b"] and not _JOIN.match(s[ahead[0]["b"]:ahead[1]["a"]]) and not re.search(r"\bfrom\s$", s[:same[0]["a"]]):          # "more in 2020 than in 2019: 384 as opposed to 330"
            t = ahead[same.index(n)]["t"]
            return {"focus": [t], "all": [t], "implied": False, "whole": whole}
        if re.search(r"\brespectively\b", s, re.I):
            keyed, same = [p for p in periods if p["key"]], [x for x in ctx["numbers"] if x["kind"] == n["kind"]]
            if len(keyed) == len(same) > len({k for _a, _b, k in ctx["groups"]}):
                t = keyed[same.index(n)]["t"]
                return {"focus": [t], "all": [t], "implied": False, "whole": whole}
        later = periods and all(p["a"] >= b for p in periods)
        if later and not re.search(r"\bin\s$" if self.w.lang != "en" else r"\b(?:in|on|during|for|over|at|of|by)\s(?:the\s)?$|\s$(?<!,\s)", s[:periods[0]["a"]]):          # no period yet when the number is read
            periods = []
        if periods:
            before = [p for p in periods if p["a"] < n["a"]]
            clause = [p for p in periods if a <= p["a"] < b]
            here = [p for p in before if p["a"] >= a] or ([p for p in clause if p["a"] >= n["b"]] if n["kind"] != "level" or not before else []) or before or periods
            last = here[-1] if here[0]["a"] < n["a"] else here[0]
            spoken = next((p for p in periods if p["a"] >= n["b"] and re.match(r"^\s*(?:[a-z\d]+\s){0,4}(?:in|during|for|by|at|of|on|over|from|between)\s(?:the\s|(?:the )?(?:end|start|beginning) of (?:the |that |this )?)?$|^\s?\($", s[n["b"]:p["a"]], re.I) or p.get("direct") and p["a"] >= n["b"] and len(s[n["b"]:p["a"]].split()) <= 2), None)          # "6.5 tonnes in 2024"
            en = self.w.lang == "en"          # "rose from £1.2m to £1.4m between 2023/24 and 2025/26": the periods may stand behind the numbers
            levels = [x for x in ctx["numbers"] if x["kind"] == n["kind"] and n["kind"] in ("level", "percent") and (en or x["a"] > last["b"])]
            if spoken and n["kind"] in ("level", "rank", "percent") and not re.search(r"\bthan\b|\bsince\b", s[n["b"]:spoken["a"]]) and not (n["kind"] != "level" and spoken.get("base")):
                last = spoken
                here = [last]
            elif (pair := min((p for p in (periods if en else before) if p.get("of") and p["of"][0] != p["of"][-1] and (en and not p.get("since") or p["b"] >= last["b"])), key=lambda p: (p["a"], -p["b"]), default=None)) and n in levels[:2] and len(levels) >= 2 and re.search(r"から|から、|到|至|\bto\b|变为", s[levels[0]["b"]:levels[1]["a"]]) and (not en or re.search(r"\bfrom\s(?:\w+\s){0,2}$", s[:levels[0]["a"]], re.I)):          # from A to B it went from x to y
                last = {**pair, "t": pair["of"][levels.index(n)], "of": None}
                here = [last]
            focus = [last["t"], *[p["t"] for p in here if p.get("of") is not None and p["b"] >= last["b"] and p["t"] != last["t"]]]
            if en:          # "in January to November 2025": the stretch, not only its first month
                focus += [p["t"] for p in periods if p.get("of") and p["a"] == last["a"] and p["t"] not in focus]
            focus += [p["also"] for p in periods if p.get("also") and p["t"] == last["t"]]
            years = [p["t"] for p in before if p["t"][1] - p["t"][0] > last["t"][1] - last["t"][0]]
            every = [p["t"] for p in periods]
            return {"focus": focus, "all": _once(every + focus), "implied": False, "whole": whole, "years": years}
        carried = ctx["carry"]["periods"]
        A, B = windows(q)
        focus = _once([*reversed(carried)]) if carried else _once([B, [q.n - 1, q.n - 1], whole])
        return {"focus": focus, "all": _once([*carried, *focus, A, B]) if not carried else _once(carried), "implied": True, "whole": whole}

    def _other_ranges(self, ranges: dict) -> list[list[int]]:
        q = self.q
        size = {t[1] - t[0] + 1 for t in ranges["focus"] if t}
        out = [[i, i + k - 1] for k in sorted(size) for i in range(q.n - k + 1)] + [[0, q.n - 1]]
        if q.cycle:
            out += [[i, i + q.cycle - 1] for i in range(q.n - q.cycle + 1)]
        return [t for t in _once(out) if t not in ranges["focus"]]

    def _measures(self, n: dict, ctx: dict) -> list[int]:
        q, named = self.q, ctx["measures"]
        all_ = list(range(len(q.measures)))
        if self.w.lang == "en" and (found := self._measures_near(n, ctx)):
            return found
        if n["unit"]:
            fits = [m for m in all_ if self.units[m][0] == n["unit"]]
            loose = [m for m in all_ if not self.units[m][0]]
            pool = [m for m in named if m in fits or m in loose]
            if pool:
                clear = pool if not fits or any(m in fits for m in pool) else fits
                return clear[:2]
            if fits:
                return [q.main] if q.main in fits else fits[:2]
            if not named and loose:
                return [q.main] if q.main in loose else loose[:1]
            return (named or [q.main])[:1]
        if named:
            return named[:2]
        if self.w.lang == "en" and n["kind"] == "points" and (rates := [m for m in all_ if q.measures[m]["unit"] == "%"]):
            return list(dict.fromkeys([*rates, q.main]))
        return [q.main, *(m for m in all_ if m != q.main and not q.measures[m]["count"] and q.measures[m]["agg"] == q.measures[q.main]["agg"])] if n["kind"] != "level" else [q.main]

    def _measures_near(self, n: dict, ctx: dict) -> list[int]:
        """English: the column whose word stands next to the number decides; where none does, every column with the unit of the number may be meant."""
        q, s = self.q, ctx["s"]
        cut = lambda x: re.split(r"[,;:(]|\d|\s(?:and|while|but|against|than)\s", x)          # noqa: E731
        after, before = cut(s[n["b"]:])[0].split()[:4], cut(s[:n["a"]])[-1].split()[-5:]
        after = [x for x in after if x not in "£$€"]
        if after and after[-1].lower() in ("of", "at", "was", "were", "and") and re.match(r"\s*[£$€]?\d", s[n["b"] + len(cut(s[n["b"]:])[0]):]):          # "£22,100 on sales of £438,000": these sales belong to the next number
            after = []
        fits = [m for m in range(len(q.measures)) if not n["unit"] or self.units[m][0] in ("", n["unit"]) or n["kind"] != "level"]
        clear = [m for m in fits if n["unit"] and self.units[m][0] == n["unit"]] if n["kind"] == "level" else []
        for words in (after, before):
            near = [m for m in self._measures_en(" ".join(words).lower()) if m in fits] if words else []
            if near and (not clear or set(near) & set(clear)):
                return ([m for m in near if m in clear] or near)[:2]
        if clear:
            return sorted(clear, key=lambda m: (m not in ctx["measures"], bool(PLAN.search(q.measures[m]["name"])), m))[:3]
        if n["kind"] != "level" and ctx.get("just") is not None:          # "worth £50,209, 39% down on 2024": of the same column
            return list(dict.fromkeys([ctx["just"], *ctx["measures"][:1]]))
        if n["kind"] == "level" and not n["unit"]:          # "39 roofing jobs", "23 ceremonies": the rows, or a column that is called Number
            counted = [m for m in fits if q.measures[m]["count"] and q.rowwise or COUNTED.search(q.measures[m]["name"])]
            if n["text"].endswith("times"):          # "called out 1,115 times"
                return counted
            plain = [m for m in fits if not self.units[m][0] and q.measures[m]["agg"] != "mean" and not q.measures[m]["count"]]          # a number without £ is rarely money
            rest = ([q.main] if not ctx["named"] else [])
            return list(dict.fromkeys([*ctx["measures"][:2], *(plain + rest if self.units[q.main][0] in ("£", "$", "€") else rest), *(counted if after else [])]))[:5]
        return []

    def _candidates(self, n: dict, ctx: dict, subjects: dict, ranges: dict, clause: tuple[int, int], narrow: bool = False) -> list[tuple]:
        """[(expression, kind, measure)]. ``narrow``: only what the named group and period say directly (used to look for another owner)."""
        q, s, kind, out = self.q, ctx["s"], n["kind"], []
        a, b = clause
        part = s[a:b]
        average = bool(self.re["average"].search(part))
        base = "yoy" if self.re["yoy"].search(s) else "prev" if self.re["prev"].search(s) else ""
        before, after = s[a:n["a"]], s[n["b"]:b]
        if self.w.lang == "en" and kind in ("level", "percent") and re.search(r"\bfrom\s(?:(?:just|about|over|only|nearly|around) )*$", before) and re.match(r"(?:\s[a-z]+){0,3} to\s(?:(?:just|about|over|only|nearly|around) )*[£$€]?\d", after, re.I) and len([p for p in ctx["periods"] if p["key"]]) == 1:          # "fell in 2023/24, from £387,000 to £171,000"
            for m in self._measures(n, ctx):
                for g in subjects["sets"]:
                    out += [({"op": "val", "m": m, "d": {str(k): v for k, v in (g or {}).items()}, "t": [t[0] - k, t[1] - k]}, "level", m) for t in ranges["focus"] if t for k in {t[1] - t[0] + 1, q.cycle or 1} if t[0] >= k]
        if self.w.lang == "en":          # "1,200 visitors more", "fell by just over 1,200"
            after_words = re.sub(r"^\s(?!more|fewer|less|higher|lower|extra)[a-z]+(?=\s(?:more|fewer|less|higher|lower|lighter|heavier|up|down)\b)", "", after)
            before_words = re.sub(rf"(?:\b(?!by|of|to|up|down|a further|another|an extra|an additional){_QUALIFIER}\s+)+$", "", s[:n["a"]], flags=re.I)
            gap = bool(self.re["gap_after"].match(after_words) or self.re["gap_before"].search(before_words))
        else:
            gap = bool(self.re["gap_after"].match(after) or self.re["gap_before"].search(s[:n["a"]])) and not self.re["to_after"].match(after)
        def V(m, t, g):          # noqa: N802
            return {"op": "val", "m": m, "d": {str(k): v for k, v in (g or {}).items()}, **({"t": t} if t else {})}

        plan = next((m for m in range(len(q.measures)) if PLAN.search(q.measures[m]["name"])), None) if self.w.lang == "en" and kind in ("level", "percent") and re.match(r"\s(?:[a-z]+\s){0,3}(?:under|over|above|below|more than|less than) (?:[a-z]+\s){0,3}(?:budget|target|plan|forecast)", after, re.I) else None
        if plan is not None:          # "£300 under budget"
            for g in subjects["sets"]:
                for t in ranges["focus"]:
                    for m in range(len(q.measures)):
                        if m != plan and self.units[m] == self.units[plan]:
                            out.append((two("diff" if kind == "level" else "pct", V(m, t, g), V(plan, t, g)), "diff" if kind == "level" else "pct", m))
        sharing = bool(self.re["share"].search(part)) or self.w.lang == "en" and bool(re.match(r"\sof\b", after))

        def pairs(t) -> list[tuple]:
            """(later, earlier) for a change"""
            if not t:
                return []
            size, found = t[1] - t[0] + 1, []
            yearly = q.cycle or 1
            for p in ctx["periods"]:          # "569 more than in May": May is what it is compared with (in Japanese it stands before より)
                if p["t"] and p["key"] and p["b"] <= n["a"] and (re.match(r"\s?(?:の\S{1,8})?(?:より|に比べ|と比べ|に対し|相比)", s[p["b"]:]) or re.search(r"(?:比|与|than in |than |[Cc]ompared with |[Cc]ompared to )$", s[:p["a"]])) and p["t"][1] - p["t"][0] == size - 1:
                    others = _once([u for u in [*ranges["all"], *ctx["carry"]["periods"]] if u and u != p["t"] and u[1] - u[0] == size - 1]) if size else []
                    if others:
                        return [(u, p["t"]) for u in others]
            back = lambda k: [t[0] - k, t[1] - k] if t[0] - k >= 0 else None          # noqa: E731
            if base == "yoy":
                found = [(t, back(yearly))]
            elif base == "prev":
                found = [(t, back(size))]
            against = [p for p in ctx["periods"] if p.get("base") and p["t"] and p["t"] != t] if self.w.lang == "en" else []
            if against and not base:          # "than in 2023/24", "since April 2024"
                near = [p for p in against if p["a"] >= n["b"]] or against
                return [(t, p["t"]) for p in near] if t not in [p["t"] for p in near] else []
            named = [(t, u) for u in ranges["all"] if u and u != t and u[1] < t[0]] + [(u, t) for u in ranges["all"] if u and u != t and u[0] > t[1]]
            for p in ctx["periods"] if ctx else []:
                if p.get("of") and p["of"][0] != p["of"][-1]:
                    named.append((p["of"][-1], p["of"][0]))
            if self.re["first"].search(s):
                named.append((t, [0, size - 1]))
            if base and found[0][1]:
                return _once(found + (named if len([p for p in ctx["periods"] if p["key"]]) > 1 else []))
            if named:
                return _once(named)
            return [(t, u) for u in (back(yearly), back(size), [0, size - 1], [0, 0]) if u and u != t] if not base else []
        for m in self._measures(n, ctx):
            agg, percent = q.measures[m]["agg"], q.measures[m]["unit"] in ("%", "％")
            for g in subjects["sets"]:
                for t in ranges["focus"]:
                    if kind == "level" and not gap or kind == "percent" and percent and not self.re["gap_after"].match(after):
                        x = V(m, t, g)
                        if average and agg != "mean" and self.re["each_group"].search(s):
                            for d in range(len(q.dims)):
                                out.append((two("times", x, {"op": "n", "of": "groups", "m": m, "dim": d}), "level", m))
                        if average and agg == "sum" and q.grain in ("year", "fiscal") and re.search(r"月平均|月均|1か月|(?:a|per|each|every) month|monthly", s, re.I):
                            out.append((two("times", x, {"op": "k", "v": 12}), "level", m))
                        if average and agg == "sum":
                            if t and t[1] > t[0]:
                                out.append(({**x, "op": "per"}, "level", m))
                            elif self.w.lang == "en":          # "39 jobs in January, when five a month is normal"
                                out.append((x, "level", m))
                            for y in ctx["carry"]["periods"] if not narrow and not ctx["periods"] else []:
                                out.append(({**V(m, y, g), "op": "per"}, "level", m))
                        else:
                            out.append((x, "level", m))
                            if t and t[1] > t[0] and agg == "last":
                                out.append((x, "level", m))
                        if base and not narrow and t and re.search(r"(?:前の?(?:年度?|月|年)|前年同[月期]|the (?:year|month|quarter|week) before|(?:a|one) (?:year|month|quarter|week) earlier|last year|上年|上个月|去年)[^、。,]*$", before) or t and base and not narrow and re.match(rf"\s*(?:[a-z]+\s)?(?:in |during )?(?:(?:in )?the (?:same|corresponding) (?:month|period|quarter|week|time) )?(?:of )?(?:{_YEAR_BACK}|the (?:month|quarter|week|day) before|the previous (?:month|quarter|week|day)|(?:a|one) (?:month|quarter|week|day) earlier)", after, re.I):
                            for later, earlier in pairs(t):
                                out.insert(0, (V(m, earlier, g), "level", m))
                    if kind == "level" and gap and self.w.lang == "en" and re.search(r"\blost\s(?:[a-z]+\s)*$", before) and (self.value(_freeze(V(m, t, g))) or 0) < 0:          # "lost £22,400": the result itself
                        out.append((V(m, t, g), "level", m))
                    if kind == "level" and gap or kind == "points" and percent:
                        for later, earlier in pairs(t):
                            if earlier:
                                out.append((two("diff", V(m, later, g), V(m, earlier, g)), "diff", m))
                        if not narrow:
                            for h in subjects["pairs"]:
                                if g and {h[0]: [h[1]]} != g and h[0] in g:
                                    out.append((two("diff", V(m, t, g), V(m, t, {h[0]: [h[1]]})), "diff", m))
                            if g and agg == "mean":
                                out.append((two("diff", V(m, t, g), V(m, t, None)), "diff", m))
                    if kind == "points" and g and agg != "mean":
                        for later, earlier in pairs(t):
                            if earlier:
                                out.append((two("diff", two("share", V(m, later, g), V(m, later, None)), two("share", V(m, earlier, g), V(m, earlier, None))), "diff", m))
                    if kind == "percent":
                        if not sharing or self._way(s, a, b, n):
                            for later, earlier in pairs(t):
                                if earlier:
                                    out.append((two("pct", V(m, later, g), V(m, earlier, g)), "pct", m))
                            if not narrow:
                                for h in subjects["pairs"]:
                                    if g and {h[0]: [h[1]]} != g and h[0] in g:
                                        out.append((two("pct", V(m, t, g), V(m, t, {h[0]: [h[1]]})), "pct", m))
                        if agg != "mean":
                            if g:
                                out.append((two("share", V(m, t, g), V(m, t, None)), "share", m))
                                if len(g) > 1:
                                    out += [(two("share", V(m, t, g), V(m, t, {d: v})), "share", m) for d, v in g.items()]
                                for later, earlier in pairs(t):
                                    if earlier:
                                        out.append((two("share", two("diff", V(m, later, g), V(m, earlier, g)), two("diff", V(m, later, None), V(m, earlier, None))), "share", m))
                            for u in [*ranges["all"], *ranges.get("years", [])] if not narrow else []:
                                if t and u and u != t and u[0] <= t[0] and t[1] <= u[1] and (g or self.w.lang != "en" or not any(k[1] <= n["a"] for k in ctx["groups"])):          # "Bills alone make up 20% …" is not about everybody
                                    out.append((two("share", V(m, t, g), V(m, u, g)), "share", m))
                            some = _once([p["t"] for p in ctx["periods"] if p["t"] and p["t"][0] == p["t"][1]])
                            if self.re["together"].search(s) and len(some) > 1:
                                for u in [*ranges["all"], *(y for y in map(self._range, {str(when.start(q.times[i]).year) for i, _j in some} | {f"FY{when.start(q.times[i]).year - (when.start(q.times[i]).month < 4)}" for i, _j in some} if q.grain != "name" else ()) if y)]:
                                    if u and u[1] - u[0] >= len(some):
                                        x = V(m, None, g) | {"ts": sorted(i for i, _j in some)}
                                        out.append((two("share", x, V(m, u, g)), "share", m))
                        both = [k for k in ctx["measures"] if q.measures[k]["agg"] == "sum"] if not narrow else []
                        if self.w.lang == "en" and not narrow and (rate := re.search(r"\b([a-z]+) rate\b", s, re.I)):          # "the repair rate": repaired of all that was brought in
                            top = [i for i in self._measures_en(rate[1].lower()) or range(len(q.measures)) if q.measures[i]["agg"] == "sum" and not q.measures[i]["count"]][:3]
                            out += [(two("share", V(i, t, g), V(j, t, g)), "share", i) for i in top for j in range(len(q.measures)) if j != i and self.units[i] == self.units[j] and q.measures[j]["agg"] == "sum" and not q.measures[j]["count"]]
                        if self.w.lang == "en" and not narrow and (of := re.search(r"(?:%|per cent)\sof (?:all |the |our |its |their )*([a-z]+)", s, re.I)):          # "3% of bookings were missed"
                            low = self._measures_en(of[1].lower())[:1]
                            out += [(two("share", V(i, t, g), V(low[0], t, g)), "share", i) for i in range(len(q.measures)) if low and i != low[0] and self.units[i] == self.units[low[0]] and q.measures[i]["agg"] == "sum" and not q.measures[i]["count"]]
                        if len(both) > 1 and m == both[0] and re.search(r"率|割合|\brates?\b|share|比例", s):          # the repair rate: repaired / brought in
                            out += [(two("share", V(i, t, g), V(j, t, g)), "share", i) for i in both for j in both if i != j]
                    if kind == "times":
                        for later, earlier in pairs(t):
                            if earlier:
                                out += [(two("times", V(m, later, g), V(m, earlier, g)), "times", m), (two("times", V(m, earlier, g), V(m, later, g)), "times", m)] if not base else [(two("times", V(m, later, g), V(m, earlier, g)), "times", m)]
                        if not narrow:
                            for h in subjects["pairs"]:
                                if g and {h[0]: [h[1]]} != g and h[0] in g:
                                    out += [(two("times", V(m, t, g), V(m, t, {h[0]: [h[1]]})), "times", m), (two("times", V(m, t, {h[0]: [h[1]]}), V(m, t, g)), "times", m)]
                            if g and agg == "mean":
                                out.append((two("times", V(m, t, g), V(m, t, None)), "times", m))
                    if kind == "rank" and g:
                        d, (i, *_r) = next(iter(g.items()))
                        out.append(({"op": "rank", "m": m, "dim": d, "d": {str(k): v for k, v in g.items()}, **({"t": t} if t else {}), **({"low": True} if self.re["low"].search(s) else {})}, "rank", m))
                    if kind == "run" and t and not narrow:
                        for low in (False, True):
                            out.append(({"op": "streak", "m": m, "t": [0, t[1]], "d": {str(k): v for k, v in (g or {}).items()}, **({"low": True} if low else {})}, "streak", m))
                if self.re["together"].search(s) and kind == "level" and not narrow:
                    some = _once([p["t"] for p in ctx["periods"] if p["t"] and p["t"][0] == p["t"][1]])
                    if len(some) > 1 and agg == "sum":
                        out.append((V(m, None, g) | {"ts": sorted(i for i, _j in some)}, "level", m))
            if kind == "run" and q.n:
                spans = _once([*[p["t"] for p in ctx["periods"] if p["t"]], ranges["whole"]])
                out = [({"op": "n", "of": "times", "m": m, "t": t}, "n", m) for t in spans if t[1] > t[0] or t == ranges["whole"]] + out
            if kind in ("count", "level") and not n["step"] < 1 and n["v"] <= 200:
                words = s[max(0, n["a"] - 12):n["b"] + 12].lower()
                for d, dim in enumerate(q.dims):
                    if kind == "count" or not n["unit"] and flat(dim["name"]).lower() in words or q.dims and re.match(r"\s*(?:groups|sites|branches|places|の?(?:店|校|館|路線|地域|地区|部門|支店|区|品目|種類|家|个))", s[n["b"]:]):
                        out.append(({"op": "n", "of": "groups", "m": m, "dim": d}, "n", m))
        if self.w.lang == "en" and kind in ("level", "percent") and not narrow and q.n and _EXTREME.search(s[clause[0]:clause[1]]) and not re.search(r"\baverag", s[clause[0]:n["a"]], re.I) and not [p for p in ctx["periods"] if p["key"] and p["t"] and p["t"][0] == p["t"][1]]:          # "with a best of £5,500", "never under 203,000 a month"
            for m in self._measures(n, ctx):
                for g in subjects["sets"]:
                    line = [(v, i) for i in range(q.n) if (v := self.value(_freeze(V(m, [i, i], g)))) is not None and (kind == "level") == (q.measures[m]["unit"] != "%")]
                    out += [(V(m, [i, i], g), "level", m) for _v, i in ([max(line), min(line)] if line else [])]
        two_named = self._ratio(n, ctx, ranges, subjects, s) if kind == "level" and not gap else []
        return two_named + out

    def _ratio(self, n: dict, ctx: dict, ranges: dict, subjects: dict, s: str) -> list[tuple]:
        """Money per visitor, visitors per opening day: one measure divided by another."""
        if self.w.lang == "en" and n["unit"] in ("£", "$", "€"):          # "about £109 apiece", "a tonne fetched £10.60"
            money = [m for m, u in enumerate(self.units) if u[0] == n["unit"] and not PLAN.search(self.q.measures[m]["name"])][:2]
            each = [m for m, x in enumerate(self.q.measures) if x["agg"] == "sum" and self.units[m][0] != n["unit"] and (re.search(r"\b(?:apiece|each|a time)\b", s, re.I) and (x["count"] or COUNTED.search(x["name"])) or any(re.search(rf"\b(?:a|an|per|each|every) {re.escape(self.w.singular(y))}\b", s, re.I) for y in re.findall(r"[a-z]{4,}", x["name"].lower())))]
            if ctx["carry"].get("used") in each:          # "395 sales, at about £109 apiece": per sale
                each = [ctx["carry"]["used"]]
            if each:
                return [(two("times", val(a, t, {str(k): v for k, v in (g or {}).items()}), val(b, t, {str(k): v for k, v in (g or {}).items()})), "level", a) for a in money for b in each for g in subjects["sets"] for t in ranges["focus"]]
        if len(ctx["measures"]) < 2 or not re.search(r"割った|割る|除以|あたり|当たり|につき|単価|\bper\b|each|每|平均", s, re.I):
            return []
        x, out = ctx["measures"][:2], []
        for a, b in (x, x[::-1]):
            if n["unit"] and self.units[a][0] and self.units[a][0] != n["unit"]:
                continue
            for g in subjects["sets"]:
                for t in ranges["focus"]:
                    d = {str(k): v for k, v in (g or {}).items()}
                    out.append((two("times", val(a, t, d), val(b, t, d)), "level", a))
        return out

    def _match(self, n: dict, tried: list, way: int, ctx: dict | None, subjects: dict | None, ranges: dict | None) -> dict | None:
        if ctx:
            tried = [f for f in self._facts(n, ctx, subjects, ranges)] + tried
        moved = ctx and self.w.lang == "en" and n["kind"] == "percent" and self._way_en(ctx["s"], *self._clause(ctx["s"], n), n) and not re.match(r"\s?(?:[a-z]+\s)?of\b", ctx["s"][n["b"]:]) and not re.search(rf"\bto (?:{_QUALIFIER} )*$", ctx["s"][:n["a"]], re.I)          # "16% higher" is a change, never a share; "risen to 16%" is one
        mean = ctx and self.w.lang == "en" and self.q.n and re.search(rf"\baverag(?:e[ds]?|ing) (?:{_QUALIFIER} )*$", ctx["s"][:n["a"]], re.I)          # "averaged about 5,060 a month" is not the figure of one month
        for x, kind, m in tried:
            v = self.value(_freeze(x))
            if v is None:
                continue
            if v < 0 and kind == "level" and (n["sign"] < 0 or ctx and self.w.lang == "en" and _LESS.search(ctx["s"])):          # "a loss of £3,600"
                v = -v
            if kind == "times" and ctx and not self._turned(n, x, ctx):
                continue
            if kind == "share" and moved or mean and x["op"] == "val" and self.q.measures[m]["agg"] != "mean":
                continue
            signed = kind in ("pct", "diff")
            if signed and way and v and (v > 0) != (way > 0):
                continue
            if self._same(n, abs(v) if signed or kind == "share" and v < 0 else v, kind, m):
                return {"x": x, "m": m, "kind": kind}
        return None

    def _turned(self, n: dict, x: dict, ctx: dict) -> bool:
        """「1月は8月の1.6倍」 says January / August. The other way round is another statement."""
        s = ctx["s"]
        if self.w.lang == "en":
            return self._turned_en(n, x, ctx)
        near = re.compile(r"(?:の|的)(?:[^、。,]{1,10}?(?:の|的))?\s?(?:約|およそ|约|大约)?$")          # 「8月の来場者数の約」
        for _a, b, (d, g) in reversed(ctx["groups"]):
            if b <= n["a"] and near.match(s[b:n["a"]]) and any(leaf.get("d", {}).get(str(d)) for leaf in leaves(x)):
                return x["b"].get("d", {}).get(str(d)) == [g] and x["a"].get("d", {}).get(str(d)) != [g]
        for p in reversed(ctx["periods"]):
            if p["b"] <= n["a"] and near.match(s[p["b"]:n["a"]]) and p["t"] and p["key"]:
                b = x["b"]
                return p["t"][0] % self.q.cycle == b["ts"][0] % self.q.cycle if b.get("ts") and self.q.cycle else b.get("t") == p["t"]
        return True

    def _turned_en(self, n: dict, x: dict, ctx: dict) -> bool:
        """"Ashcombe sold three times as much as Dunmere": Ashcombe / Dunmere, "in August 1.6 times as many as in January": August / January."""
        s, top, low = ctx["s"], leaves(x["a"])[0], leaves(x["b"])[0]
        first = lambda all_: next((k for k in [*reversed([g for g in all_ if g[1] <= n["a"] and not _THAN.search(s[:g[0]])]), *(g for g in all_ if g[0] >= n["b"])]), None)          # noqa: E731
        if top.get("d") and low.get("d") and top["d"] != low["d"]:
            d = next(iter(top["d"]))
            mine = first([g for g in ctx["groups"] if str(g[2][0]) == d])
            return mine is None or top["d"][d] == [mine[2][1]]
        spans = lambda leaf: leaf.get("ts") or leaf.get("t") or []          # noqa: E731
        if spans(top) == spans(low) or not top.get("ts") and self._way_en(s, *self._clause(s, n), n) or any(p.get("of") and p["of"][0] != p["of"][-1] for p in ctx["periods"]):
            return spans(top) == spans(low) or spans(top)[0] >= spans(low)[0] or self._way(s, *self._clause(s, n), n) < 0
        mine = first([(p["a"], p["b"], p["t"]) for p in ctx["periods"] if p["t"] and p["key"] and not p.get("base")])
        if mine is None:
            return True
        return mine[2][0] % (self.q.cycle or 10 ** 6) in [i % (self.q.cycle or 10 ** 6) for i in top["ts"]] if top.get("ts") else spans(top) == mine[2]

    def _same(self, n: dict, v: float, kind: str, m: int) -> bool:
        if kind in ("level", "diff") and n["kind"] == "level":
            unit, factor = self.units[m]
            en = self.w.lang == "en"
            v = v * (1 if en and not n["unit"] else factor)          # "1,468" under a line that says "Hours"
            scale = n["ufactor"] if n["unit"] and n["unit"] == unit or not unit and not en else 1          # "415,900 tonnes" of a column "Tonnes sold"
            w, step = n["v"] * scale, n["step"] * scale
        else:
            w, step = n["v"], n["step"]
        if n["over"] or n["under"]:          # "more than 10,000", "just under 30%": on the right side, and not far away
            wide = max(step, 10 ** (len(str(int(abs(w)))) - 1) * .1 if w else 0) * (1 if step >= 10 else 5)
            if self.w.lang == "en":          # nobody says "just over 372" of 400, or "just over 149,000" of 153,700
                last = step if w != int(w) or not w else 10 ** (len(str(int(abs(w)))) - len(str(int(abs(w))).rstrip("0")))
                if round(w / last) % 5 and (last == 1 or last == step and w != int(w) or abs(w) / last >= 10):
                    wide = last
            return w <= v <= w + wide if n["over"] else w - wide <= v <= w
        return abs(v - w) <= step * .5 + max(abs(v), 1) * 1e-9

    def _facts(self, n: dict, ctx: dict, subjects: dict, ranges: dict) -> list[tuple]:
        """The numbers that this chapter was built from, as far as they speak of the same group and period as the sentence."""
        out = []
        kinds = {"pct": "percent", "share": "percent", "times": "times", "rank": "rank", "streak": "run", "n": None, "r": "level", "val": "level", "per": "level", "diff": "level"}
        sets = [{str(k): sorted(v) for k, v in (g or {}).items()} for g in subjects["sets"]]
        spoken = [{str(d): [g]} for d, g in subjects["all"]] + sets
        periods = [p["t"] for p in ctx["periods"] if p["t"]]
        told = [p for p in ctx["periods"] if p.get("base")]
        step = None if self.w.lang != "en" or told else (lambda t: self.q.cycle or 1) if self.re["yoy"].search(ctx["s"]) else (lambda t: t[1] - t[0] + 1) if self.re["prev"].search(ctx["s"]) else None
        lone = {p["t"][0] % self.q.cycle for p in ctx["periods"] if p["t"] and self.q.cycle} if self.q.n else set()
        for x in ctx["facts"]:
            m = x["m"] if "m" in x else leaves(x)[0]["m"]
            op, k = x["op"], kinds.get(x["op"])
            percent = self.q.measures[m]["unit"] in ("%", "％")
            if op == "diff" and (percent or x["a"]["op"] == "share"):
                k = "points"
            if op in ("val", "per") and percent:
                k = "percent"
            if op == "times" and n["kind"] == "level" and x["b"].get("m") != x["a"].get("m"):
                k = "level"
            if k and k != n["kind"] or not k and n["kind"] not in ("run", "count", "level"):
                continue
            if op == "r":
                continue
            if op == "n":
                out.append((x, "n", m))
                continue
            if op in ("rank", "streak"):
                out.append((x, op, m))
                continue
            parts = leaves(x)
            named = [p["d"] for p in parts if p.get("d")]
            many = next((d for d in named if len(next(iter(d.values()))) > 1), None)
            if many and len(ctx["groups"]) > 1 and sorted({g for _a, _b, (d, g) in ctx["groups"] if str(d) in many}) != sorted(next(iter(many.values()))):
                continue          # "the top 2, A and B" with other names than those of the calculation
            if any(d not in spoken and not (len(next(iter(d.values()))) > 1) for d in named) or not named and None not in subjects["sets"]:
                continue
            if named and op in ("val", "per", "pct") and parts[0]["d"] not in sets:
                continue
            times = [p.get("t") for p in parts if p.get("t")]
            told = [p["t"] for p in ctx["periods"] if p["t"] and (p["key"] and not p.get("inner") or p.get("span"))]
            if periods and times and (times[0] not in periods and (len(times) < 2 or times[1] not in periods) or len(times) > 1 and len(_once(told)) > 1 and any(t not in periods for t in times)):
                continue
            if not periods and times and ctx["carry"].get("spoken") and not any(t in ctx["carry"]["periods"] for t in times):
                continue          # the sentence before named another period
            if step and op in ("pct", "diff", "times") and len(times) == 2 and times[0] != times[1] and times[0][0] - times[1][0] != step(times[0]):
                continue          # "43% more than the year before" is not 43% more than two years before
            if any(p.get("ts") for p in parts) and lone and not any(p["ts"][0] % self.q.cycle in lone for p in parts if p.get("ts")):
                continue
            if op in ("val", "per") and times and not ranges["implied"] and times[0] not in ranges["focus"]:
                continue
            out.append((x, {"val": "level", "per": "level", "times": "level" if k == "level" else "times"}.get(op, op), m))
        return out

    def _told(self, x: dict) -> dict:
        v = self.value(_freeze(x["x"]))
        kind, m = x["kind"], x["m"]
        percent = self.q.measures[m]["unit"] in ("%", "％")
        form = {"level": "level", "diff": "points" if percent or x["x"].get("a", {}).get("op") == "share" else "level", "streak": "count", "n": "count"}.get(kind, kind)
        return {"right": self.w.number(abs(v) if kind in ("pct", "diff") else v, form, self.q.measures[m]["unit"] if form == "level" else "")}

    def _right(self, n: dict, tried: list, way: int) -> dict:
        """The number that should stand there: the nearest of those that the sentence can mean."""
        best = None
        for x, kind, m in tried:
            v = self.value(_freeze(x))
            if v is None or not v:
                continue
            if kind in ("pct", "diff") and way and (v > 0) != (way > 0):
                continue
            w = n["v"] / (self.units[m][1] if kind in ("level", "diff") and n["kind"] == "level" else 1)
            far = abs(abs(v) - w) / max(abs(v), abs(w), 1e-9)
            if best is None or far < best[0] - 1e-9:
                best = (far, {"x": x, "kind": kind, "m": m})
            if kind == "level" and n["kind"] == "level":          # the first reading is the plainest one
                break
        return {**self._told(best[1]), "x": best[1]["x"]} if best else {}


def _once(items: list) -> list:
    out: list = []
    for x in items:
        if x not in out:
            out.append(x)
    return out


def _freeze(x):
    if isinstance(x, dict):
        return tuple(sorted((k, _freeze(v)) for k, v in x.items()))
    return ("[]", *map(_freeze, x)) if isinstance(x, (list, tuple)) else x


def _thaw(x):
    if isinstance(x, tuple) and x and x[0] == "[]":
        return [_thaw(v) for v in x[1:]]
    return {k: _thaw(v) for k, v in x} if isinstance(x, tuple) else x


__all__ = ["Checker", "flat", "base_unit", "per"]
