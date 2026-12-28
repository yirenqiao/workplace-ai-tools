"""Does every number of a sentence agree with the table? Plain code, no model.

It is not enough that a number occurs somewhere. 「大阪は12%増えた」 is wrong when the 12% belongs to Tokyo, when it belongs to another
year, or when it was a fall. So the sentence is read first: which groups, which periods, which measure, which direction. From these the
possible values are calculated, and the number has to be one of them. What agrees gets a link to its calculation; what does not agree
gets a reason, and the number that would be right.

ok | subject | period | direction | unit | value | skip (nothing to check: top 3, "per 1 kg")
"""
from __future__ import annotations

import re
import unicodedata
from functools import lru_cache

from . import when
from .calc import Cube, leaves
from .find import per, two, val, windows
from .words import Words

_N = r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?"
_KANJI = {c: i for i, c in enumerate("〇一二三四五六七八九十")} | {"两": 2}
_SCALE = {"億": 1e8, "亿": 1e8, "万": 1e4, "千": 1e3, "百万": 1e6, "million": 1e6, "billion": 1e9, "thousand": 1e3, "k": 1e3, "m": 1e6}
_UNITS = r"百万円|千円|万円|円|元|ドル|dollars?|yen|人|名|件|個|个|冊|册|本|枚|台|回|次|kwh|mwh|kg|キロ|トン|吨|tonnes?|tons?|t(?![a-z])|g(?![a-z])|m3|立方米|km|l(?![a-z])|℃|°c|度|点|分|秒|時間(?!帯)|小时|hours?|歳|戸|世帯|箱|食|匹|頭|crates?|members?|people|visitors?|records?"
_TOKEN = re.compile(rf"""(?P<sign>(?<![A-Za-z\d])[+\-−▲△])?(?<![A-Za-z\d.,])(?P<n>{_N})\s?
  (?:(?P<s1>億|亿)(?:(?P<n2>{_N})(?P<s2>万))?|(?P<s3>百万|万|千)(?!\d*つ)(?P<n3>{_N})?|(?P<s4>million|billion|thousand|k(?![a-z])|m(?![a-z\d³])))?\s?
  (?P<u>%|percentage\spoints?|percent(?!age)|成(?![功人長])|割(?!合|っ|る|り)(?:(?P<bu>\d)分)?|ポイント|pt|个百分点|百分点|points?|倍|times|x(?![a-z])|(?:か|カ|ヶ|ケ|箇|个)月間?|months?|四半期|quarters?|年間|年連続|年(?=の間|続)|years?|日間|days?|(?:st|nd|rd|th)(?![a-z])|位|番目|つ|か所|カ所|{_UNITS})?""", re.I | re.X)
_WORDY = re.compile(r"(?P<half>半分|半数|半減|一半|(?<!first )(?<!second )(?<!latter )\bhalf\b|halved)|(?P<two>倍増|翻倍|翻了一番|\bdoubled\b|\btwice\b)|(?P<k>[一二三四五六七八九十两]{1,2})(?P<ku>割|倍|位|成|(?:か|カ|ヶ|个)月)|(?P<ord>second|third|fourth|fifth)[- ](?=largest|highest|biggest|most|smallest|lowest)", re.I)
_BASE = [(re.compile(r"^(百万)"), 1e6), (re.compile(r"^(千|thousand\s?)"), 1e3), (re.compile(r"^(十億|billion\s?)"), 1e9), (re.compile(r"^(億|亿)"), 1e8), (re.compile(r"^(万)"), 1e4), (re.compile(r"^(million\s?)"), 1e6)]
_SAME = {"名": "人", "个": "個", "册": "冊", "次": "回", "キロ": "kg", "yen": "円", "dollar": "ドル", "people": "人", "member": "人", "visitor": "人", "record": "件", "立方米": "m3", "吨": "t", "トン": "t", "tonne": "t", "ton": "t", "crate": "箱", "percent": "%", "％": "%", "min": "分", "minute": "分", "人次": "人"}
_JOIN = re.compile(r"^(?:産|分|期|度)?\s*(?:から|より|〜|~|-|–|—|至|到|to|through|until|and)\s*(?:the\s)?$", re.I)
_END = re.compile(r"[。！？\n\u3000]|;\s|(?<=[a-z\d%)])[.!?](?=\s|$)", re.I)


def flat(text: str) -> str:
    """Full width to half width, without changing any position."""
    return "".join(n if c != "\u3000" and len(n := unicodedata.normalize("NFKC", c)) == 1 else c for c in text)


def base_unit(unit: str) -> tuple[str, float]:
    """千円 -> (円, 1000); トン -> (kg, 1000)"""
    u, factor = flat(unit).strip().lower(), 1.0
    for pattern, f in _BASE:
        if pattern.match(u):
            u, factor = pattern.sub("", u, 1).strip(), f
            break
    u = _SAME.get(u, _SAME.get(u.rstrip("s"), u))
    if u == "t":
        return "kg", factor * 1000
    if u in ("時間", "小时", "hour"):
        return "分", factor * 60
    if u == "秒":
        return "分", factor / 60
    if u == "mwh":
        return "kwh", factor * 1000
    return u, factor


def _value(s: str) -> tuple[float, float]:
    """(value, step of the last digit)"""
    s = s.replace(",", "")
    return float(s), 10.0 ** -len(s.split(".")[1]) if "." in s else 1.0


class Checker:
    def __init__(self, q: Cube, w: Words):
        self.q, self.w = q, w
        self.re = {k: re.compile(w.texts[f"check.{k}"], re.I) for k in ("up", "down", "total", "average", "each_group", "yoy", "prev", "first", "about", "over", "under", "demote", "share", "gap_before", "gap_after", "to_after", "together", "low", "most", "top", "cause", "whole_time")}
        self.near = w.texts.get("check.near", "after")
        names = [(n, (d, g)) for d, dim in enumerate(q.dims) for g, n in enumerate(dim["groups"]) if n != "—" and (len(n) > (1 if not n.isdigit() else 3) or re.fullmatch(r"[\u4e00-\u9fff]", n))]
        self.names = sorted(((flat(n).lower(), k) for n, k in names), key=lambda x: -len(x[0]))
        self.labels = sorted(((flat(w.period(k)).lower(), i) for i, k in enumerate(q.times)), key=lambda x: -len(x[0]))
        self.value = lru_cache(100_000)(lambda key: q.value(_thaw(key)))
        self.units = [base_unit(m["unit"]) for m in q.measures]

    # -- reading -----------------------------------------------------------------------------------------------------------
    def groups_in(self, text: str) -> list[tuple[int, int, tuple]]:
        out, low = [], text.lower()
        for name, key in self.names:
            forms = [name] if not name.isascii() else [name, name[:-1] if name.endswith("s") and len(name) > 4 else name + "s"]
            for form in forms:
                pattern = rf"(?<![\u4e00-\u9fff\u30a0-\u30ff]){form}(?![\u4e00-\u9fff\u30a0-\u30ff])" if len(form) == 1 else re.escape(form) if not form.isascii() else rf"(?<![a-z\d]){re.escape(form)}(?![a-z\d])" if self.w.lang == "en" else rf"(?<![a-z\d]){re.escape(form)}(?![a-z])"
                for m in re.finditer(pattern, low):
                    if not any(m.start() < b and a < m.end() for a, b, _k in out):
                        out.append((m.start(), m.end(), key))
        return sorted(out)

    def _range(self, key: str) -> list[int] | None:
        """The periods of the table that lie in a named period; None when the table does not reach it."""
        q = self.q
        if not q.n:
            return None
        if q.grain == "name":
            if key.startswith("M"):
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
        if a is None:
            return None
        if q.grain in ("year", "fiscal") and when.grain_of(key) in ("year", "fiscal"):          # 「2024年」 of a table in fiscal years
            i = next((i for i, t in enumerate(q.times) if t.removeprefix("FY") == key.removeprefix("FY")), None)
            return None if i is None else [i, i]
        inside = [i for i, t in enumerate(q.times) if when.start(t) >= a and when.end(t) <= b]
        return [inside[0], inside[-1]] if inside else None

    def periods_in(self, text: str, before: str | None = None) -> list[dict]:
        """[{a, b, t: [i, j] | None, key}] with 「8月」 and 「前年11月」 put into the right year. ``before``: the period spoken of just now."""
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
        context = before
        for a, b, key in sorted(found):
            shift = re.search(r"(前年度?|前の年度?|昨年度?|上年|去年)の?$", text[:a])
            if key.startswith("HX"):
                year = context if context and when.grain_of(context) in ("year", "fiscal") else None
                y = year or (("FY" if self.q.grain == "month" and context and self.w.lang == "ja" else "") + (str(when.start(context).year) if context and when.start(context) else "2000"))
                key = f"{y}-H{key[-1]}"
            elif key.startswith("M") and self.q.grain != "name":
                key = self._which(key, context, out[-1] if out else None, text[out[-1]["b"]:a] if out else "")
            if shift and context and when.start(key):
                key = self._year_back(key)
            context = key
            out.append({"a": a, "b": b, "key": key, "t": self._range(key)})
        joined = []
        for x, y in zip(out, out[1:]):
            if _JOIN.match(text[x["b"]:y["a"]]) and x["t"] and y["t"] and y["t"][1] >= x["t"][0] and not re.fullmatch(r"\s*and\s*", text[x["b"]:y["a"]], re.I):
                joined.append({"a": x["a"], "b": y["b"], "key": "", "t": [x["t"][0], y["t"][1]], "of": (x["t"], y["t"])})
        spans = [j for j in joined if re.search(r"[〜~–—-]|至", text[j["a"]:j["b"]])]          # from 2024年1月〜8月 to 2025年1月〜8月: a pair of stretches
        for j in spans:
            j["span"] = True
            for x in out:
                if j["a"] <= x["a"] and x["b"] <= j["b"]:
                    x["inner"] = True
        units = sorted(spans + [x for x in out if x["t"] and not any(j["a"] <= x["a"] and x["b"] <= j["b"] for j in spans)], key=lambda p: p["a"])
        for x, y in zip(units, units[1:]):
            if spans and (x in spans or y in spans) and re.fullmatch(r"\s*(?:から|到|to)\s*", text[x["b"]:y["a"]]):
                joined.append({"a": x["a"], "b": y["b"], "key": "", "t": [min(x["t"][0], y["t"][0]), max(x["t"][1], y["t"][1])], "of": (x["t"], y["t"])})
        for x in out:          # 「2025年8月までの6か月」, 「2025年9月からの6か月」, "the 6 months up to August 2025"
            m = re.match(r"\s*(まで|から|起)[の的]?\s*(\d+)\s*(?:か月|個月|个月|日間|天|年|四半期|个季度|半期)", text[x["b"]:])
            back = re.search(r"(\d+)\s*(?:months|days|years|quarters|half-years) (up to|from) $", text[:x["a"]]) or re.search(r"(截至)$", text[:x["a"]])
            n = 0
            if m:
                n, end = int(m[2]), m[1] == "まで"
            elif back and back[1].isdigit():
                n, end = int(back[1]), back[2] == "up to"
            elif back and (z := re.match(r"的(\d+)", text[x["b"]:])):
                n, end = int(z[1]), True
            if n and x["t"]:
                t = [x["t"][1] - n + 1, x["t"][1]] if end else [x["t"][0], x["t"][0] + n - 1]
                if t[0] >= 0 and t[1] < self.q.n:
                    joined.append({"a": x["a"], "b": x["b"] + (m.end() if m else 0), "key": "", "t": t, "of": (x["t"], x["t"]), "run": n})
        if self.re["whole_time"].search(text) and self.q.n:
            m = self.re["whole_time"].search(text)
            joined.append({"a": m.start(), "b": m.end(), "key": "", "t": [0, self.q.n - 1], "of": ()})
        return sorted(out + joined, key=lambda p: (p["a"], p["b"]))

    def _which(self, key: str, context: str | None, last: dict | None, between: str) -> str:
        """「8月」: of the year spoken of, after the month before it when it is the end of a range, or the latest one."""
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
        return fits[-1] if fits else key

    @staticmethod
    def _year_back(key: str) -> str:
        fy = "FY" if key.startswith("FY") else ""
        k = key.removeprefix("FY")
        return f"{fy}{int(k[:4]) - 1}{k[4:]}"

    def measures_in(self, text: str) -> list[int]:
        """Which measures a sentence speaks of, the most clearly named first."""
        low, score = text.lower(), []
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
            elif m["s4"]:
                scale = _SCALE[m["s4"].lower()]
                v, step = v * scale, step * scale
            u, kind = (m["u"] or "").lower(), "level"
            digits = m["n"].replace(",", "")
            if u in ("%", "percent"):
                kind = "percent"
            elif u.startswith(("割", "成")):
                kind, v, step = "percent", v * 10 + int(m["bu"] or 0), 1 if m["bu"] else 10 * step
            elif re.match(r"ポイント|pt|个百分点|百分点|percentage|points?$", u):
                kind = "points"
            elif u in ("倍", "times", "x"):
                kind = "times" if u == "倍" or v <= 50 else "level"          # "cancelled 1,321 times"
                u = "" if kind == "level" else u
            elif u in ("位", "番目", "st", "nd", "rd", "th"):
                kind = "rank"
            elif re.match(r"(?:か|カ|ヶ|ケ|箇|个)月|months?|四半期|quarters?|年間|年連続|年$|years?|日間|days?", u):
                kind = "run"
            elif u in ("つ", "か所", "カ所"):
                kind = "count"
            if kind == "level" and re.search(r"第$", text[:m.start()]) and u != "円":
                kind = "rank"
            end = m.end() if m["u"] or not text[m.start():m.end()].endswith(" ") else m.end() - 1
            sign = {"+": 1, "-": -1, "−": -1, "▲": -1, "△": -1}.get(m["sign"] or "", 0)
            around = text[max(0, m.start() - 8):m.start()]
            after = text[end:end + 8]
            if self.re["about"].search(around[-7:]) and "." not in digits and kind in ("level", "percent"):
                zeros = len(digits) - len(digits.rstrip("0"))
                step = max(step, step * 10 ** zeros)
            out.append({"a": m.start(), "b": end, "text": text[m.start():end], "v": v, "step": step, "kind": kind, "unit": base_unit(u)[0] if kind == "level" and u else "", "ufactor": base_unit(u)[1] if kind == "level" and u else 1.0, "sign": sign,
                        "over": bool(self.re["over"].match(after)), "under": bool(self.re["under"].match(after))})
        for m in _WORDY.finditer(masked):
            if any(x["a"] < m.end() and m.start() < x["b"] for x in out):
                continue
            base = {"a": m.start(), "b": m.end(), "text": m.group(), "unit": "", "ufactor": 1.0, "sign": 0, "over": False, "under": False}
            if m["half"]:
                out.append({**base, "v": 50, "step": 10, "kind": "percent", "sign": -1 if m["half"].lower() in ("半減", "halved") else 0})
            elif m["two"]:
                out.append({**base, "v": 2, "step": .4, "kind": "times"})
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
        return {"numbers": out, "causes": [{"a": m.start(), "b": m.end()} for m in self.re["cause"].finditer(low)]}

    def _sentence(self, s: str, offset: int, carry: dict, facts: list[dict]) -> list[dict]:
        groups = self.groups_in(s)
        periods = self.periods_in(s, carry["key"])
        measures = self.measures_in(s)
        hidden = [(a, b) for a, b, _k in groups] + [(p["a"], p["b"]) for p in periods if p["key"]]
        hidden += [m.span() for m in re.finditer(r"(?<!\d)1\s?\S{1,6}(?:あたり|当たり|につき)|每1\S{1,4}|\b100\s?squares|上位\s?\d+\s?(?:つ|位|か所|店|人|件|社|校)?|(?<!\d)前\s?\d+名|\btop \d+|(?:19|20)\d{2}(?:年度?)?", s, re.I)]
        out = []
        ctx = {"s": s, "groups": groups, "periods": periods, "measures": measures or carry["measures"], "named": bool(measures), "carry": carry, "facts": facts}
        numbers = self.numbers_in(s, hidden)
        for i, n in enumerate(numbers):
            out.append(self._judge(n, {**ctx, "numbers": numbers, "i": i}))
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
        return [{**n, "a": n["a"] + offset, "b": n["b"] + offset} for n in out]

    def _clause(self, s: str, n: dict) -> tuple[int, int]:
        cut = [m.end() for m in re.finditer(r"[、;；]|,(?!\d{3})" if self.w.lang != "en" else r";|, (?=and |but |while |with |up |down |against |or |making |more |less )", s)]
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
            return {**shown, "status": "ok", **good}
        # why not? The other direction, another group, another period, another unit
        if way and (x := self._match(n, tried, 0, ctx, subjects, ranges)):
            return {**shown, "status": "direction", "x": x["x"]}
        everyone = [None, *({d: [g]} for d in range(len(self.q.dims)) for g in range(min(60, len(self.q.dims[d]["groups"]))))]
        right = self._right(n, tried, way)
        for other in everyone:
            if other in subjects["sets"]:
                continue
            x = self._match(n, self._candidates(n, ctx, {**subjects, "sets": [other]}, ranges, (a, b), narrow=True), way, None, None, None)
            if x:
                d, g = next(((d, g[0]) for d, g in other.items()), (None, None)) if other else (None, None)
                return {**shown, "status": "subject", "whose": self.q.dims[d]["groups"][g] if d is not None else self.w("story.whole"), **right}
        if self.q.n:
            for t in self._other_ranges(ranges):
                x = self._match(n, self._candidates(n, ctx, subjects, {"focus": [t], "all": [t], "implied": False, "whole": ranges["whole"]}, (a, b), narrow=True), way, None, None, None)
                if x:
                    return {**shown, "status": "period", "whose": self.w.span(self.q.times, t), **right}
        if n["kind"] in ("percent", "points"):
            other = {**n, "kind": "points" if n["kind"] == "percent" else "percent"}
            if x := self._match(other, self._candidates(other, ctx, subjects, ranges, (a, b)), way, None, None, None):
                return {**shown, "status": "unit", **right}
        if n["kind"] == "level":
            for f in (10, 100, 1000, 1e4, .1, .01, .001, 1e-4):
                other = {**n, "v": n["v"] * f, "step": n["step"] * f}
                if x := self._match(other, tried, way, None, None, None):
                    return {**shown, "status": "unit", **self._told(x)}
        return {**shown, "status": "value", **right}

    def _way(self, s: str, a: int, b: int, n: dict) -> int:
        """Up or down: the word of direction that is nearest to the number, inside its clause."""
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

    def _subjects(self, ctx: dict, n: dict, a: int, b: int) -> dict:
        """The groups a number may belong to: the one that governs it, not simply any that is mentioned."""
        s, groups = ctx["s"], ctx["groups"]
        total = [m.start() for m in self.re["total"].finditer(s)]
        sets: list[dict | None] = []
        if not groups:
            carried = ctx["carry"]["groups"]
            if total:          # 「全体の61.7%にあたる」 is still about the group of the sentence before
                return {"sets": [None, *({d: [g]} for d, g in carried if n["kind"] == "percent")], "all": carried if n["kind"] == "percent" else [], "pairs": []}
            whole = {}
            for d, g in carried:
                whole.setdefault(d, [g])
            sets = [whole] if whole else []
            sets += [{d: [g]} for d, g in carried if {d: [g]} not in sets] + [None]
            return {"sets": sets, "all": carried, "pairs": carried}
        plain = [(x, y, k) for x, y, k in groups if not self.re["demote"].match(s[y:]) and not re.search(r"比$|\b(?:than|over|passed|passing) (?:the )?$", s[:x])] or groups
        inside = [g for g in plain if a <= g[0] < b]
        before = [g for g in inside if g[1] <= n["a"]]
        order = self._in_order(ctx, n) or next((g for g in groups if g[0] >= n["b"] and re.match(r"^\s*(?:[a-z\d]+\s){0,2}(?:for|at|of|from|by)\s(?:the\s)?$", s[n["b"]:g[0]], re.I)), None)
        if order:
            lead = order
        elif before:
            lead = before[-1]
        elif [g for g in inside if g[0] >= n["b"]] and not [g for g in plain if g[1] <= n["a"]]:
            lead = next(g for g in inside if g[0] >= n["b"])
        else:
            earlier = [g for g in plain if g[1] <= n["a"]]
            topic = [g for g in earlier if re.match(r"[^、,。]{0,14}?(?:は|が)", s[g[1]:])] if self.w.lang == "ja" else []
            lead = (topic or earlier or plain)[-1 if earlier else 0]
            if not earlier:          # 「来場者数は6.3%減　水族館は…」: the group only comes in the next thought
                sets.append(None)
        k = lead[2]
        rest = {}
        for x, y, (d, g) in groups:          # the group of another column that stands with it: Cラインの異物混入
            if d != k[0] and (y <= n["a"] or lead[0] > n["b"]):
                rest[d] = [g]
        if rest:
            sets.append({k[0]: [k[1]], **rest})
        sets.append({k[0]: [k[1]]})
        near_total = [t for t in total if a <= t < b]
        if near_total and (not before or max(near_total) > before[-1][0] or n["kind"] != "level"):          # 「全体は」 in the same clause
            sets.append(None) if before and max(near_total) < before[-1][0] else sets.insert(0, None)
        elif not before and [t for t in total if t < n["a"]] and not [g for g in plain if g[1] <= n["a"] and g[0] > max(t for t in total if t < n["a"])]:
            sets.insert(0, None)
        if self.re["together"].search(s) and len(groups) > 1:
            same = [g for _x, _y, (d, g) in groups if d == k[0]]
            if len(set(same)) > 1:
                sets.insert(0, {k[0]: sorted(set(same))})
        return {"sets": sets, "all": [k for _a, _b, k in groups], "pairs": [k for _a, _b, k in groups], "lead": k}

    def _in_order(self, ctx: dict, n: dict) -> tuple | None:
        """「A、B、Cの順に 12、10、8」: the third number belongs to the third name."""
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
        later = periods and all(p["a"] >= b for p in periods)
        if later and not re.search(r"\bin\s$", s[:periods[0]["a"]]):          # no period yet when the number is read
            periods = []
        if periods:
            before = [p for p in periods if p["a"] < n["a"]]
            clause = [p for p in periods if a <= p["a"] < b]
            here = [p for p in before if p["a"] >= a] or ([p for p in clause if p["a"] >= n["b"]] if n["kind"] != "level" or not before else []) or before or periods
            last = here[-1] if here[0]["a"] < n["a"] else here[0]
            spoken = next((p for p in periods if p["a"] >= n["b"] and re.match(r"^\s*(?:[a-z\d]+\s){0,3}(?:in|during|for|by|at|of)\s$", s[n["b"]:p["a"]], re.I)), None)          # "6.5 tonnes in 2024"
            levels = [x for x in ctx["numbers"] if x["kind"] == n["kind"] and n["kind"] in ("level", "percent") and x["a"] > last["b"]]
            if spoken and n["kind"] in ("level", "rank", "percent") and not re.search(r"\bthan\b|\bsince\b", s[n["b"]:spoken["a"]]):
                last = spoken
                here = [last]
            elif (pair := min((p for p in before if p.get("of") and p["of"][0] != p["of"][-1] and p["b"] >= last["b"]), key=lambda p: (p["a"], -p["b"]), default=None)) and n in levels[:2] and len(levels) >= 2 and re.search(r"から|から、|到|至|\bto\b|变为", s[levels[0]["b"]:levels[1]["a"]]):          # from A to B it went from x to y
                last = {**pair, "t": pair["of"][levels.index(n)], "of": None}
                here = [last]
            focus = [last["t"], *[p["t"] for p in here if p.get("of") is not None and p["b"] >= last["b"] and p["t"] != last["t"]]]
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
        return [q.main, *(m for m in all_ if m != q.main and not q.measures[m]["count"] and q.measures[m]["agg"] == q.measures[q.main]["agg"])] if n["kind"] != "level" else [q.main]

    def _candidates(self, n: dict, ctx: dict, subjects: dict, ranges: dict, clause: tuple[int, int], narrow: bool = False) -> list[tuple]:
        """[(expression, kind, measure)]. ``narrow``: only what the named group and period say directly (used to look for another owner)."""
        q, s, kind, out = self.q, ctx["s"], n["kind"], []
        a, b = clause
        part = s[a:b]
        average = bool(self.re["average"].search(part))
        base = "yoy" if self.re["yoy"].search(s) else "prev" if self.re["prev"].search(s) else ""
        before, after = s[a:n["a"]], s[n["b"]:b]
        gap = bool(self.re["gap_after"].match(after) or self.re["gap_before"].search(s[:n["a"]])) and not self.re["to_after"].match(after)
        sharing = bool(self.re["share"].search(part))

        def V(m, t, g):          # noqa: N802
            return {"op": "val", "m": m, "d": {str(k): v for k, v in (g or {}).items()}, **({"t": t} if t else {})}

        def pairs(t) -> list[tuple]:
            """(later, earlier) for a change"""
            if not t:
                return []
            size, found = t[1] - t[0] + 1, []
            yearly = q.cycle or 1
            for p in ctx["periods"]:          # 「5月より569件多い」: what stands before より is what it is compared with
                if p["t"] and p["key"] and p["b"] <= n["a"] and (re.match(r"\s?(?:の\S{1,8})?(?:より|に比べ|と比べ|に対し|相比)", s[p["b"]:]) or re.search(r"(?:比|与|than in |than |[Cc]ompared with |[Cc]ompared to )$", s[:p["a"]])) and p["t"][1] - p["t"][0] == size - 1:
                    others = _once([u for u in [*ranges["all"], *ctx["carry"]["periods"]] if u and u != p["t"] and u[1] - u[0] == size - 1]) if size else []
                    if others:
                        return [(u, p["t"]) for u in others]
            back = lambda k: [t[0] - k, t[1] - k] if t[0] - k >= 0 else None          # noqa: E731
            if base == "yoy":
                found = [(t, back(yearly))]
            elif base == "prev":
                found = [(t, back(size))]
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
                        if average and agg == "sum" and q.grain in ("year", "fiscal") and re.search(r"月平均|月均|1か月|(?:a|per|each) month|monthly", s, re.I):
                            out.append((two("times", x, {"op": "k", "v": 12}), "level", m))
                        if average and agg == "sum":
                            if t and t[1] > t[0]:
                                out.append(({**x, "op": "per"}, "level", m))
                            for y in ctx["carry"]["periods"] if not narrow and not ctx["periods"] else []:
                                out.append(({**V(m, y, g), "op": "per"}, "level", m))
                        else:
                            out.append((x, "level", m))
                            if t and t[1] > t[0] and agg == "last":
                                out.append((x, "level", m))
                        if base and not narrow and t and re.search(r"(?:前の?(?:年度?|月|年)|前年同[月期]|the (?:year|month) before|a year earlier|last year|上年|上个月|去年)[^、。,]*$", before) or t and base and not narrow and re.match(r"\s*(?:[a-z]+\s)?(?:a year earlier|the year before|a year ago|last year|the (?:month|quarter) before|(?:a|the) (?:month|quarter) earlier)", after):
                            for later, earlier in pairs(t):
                                out.insert(0, (V(m, earlier, g), "level", m))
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
                                if t and u and u != t and u[0] <= t[0] and t[1] <= u[1]:
                                    out.append((two("share", V(m, t, g), V(m, u, g)), "share", m))
                            some = _once([p["t"] for p in ctx["periods"] if p["t"] and p["t"][0] == p["t"][1]])
                            if self.re["together"].search(s) and len(some) > 1:
                                for u in [*ranges["all"], *(y for y in map(self._range, {str(when.start(q.times[i]).year) for i, _j in some} | {f"FY{when.start(q.times[i]).year - (when.start(q.times[i]).month < 4)}" for i, _j in some} if q.grain != "name" else ()) if y)]:
                                    if u and u[1] - u[0] >= len(some):
                                        x = V(m, None, g) | {"ts": sorted(i for i, _j in some)}
                                        out.append((two("share", x, V(m, u, g)), "share", m))
                        both = [k for k in ctx["measures"] if q.measures[k]["agg"] == "sum"] if not narrow else []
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
                    if kind == "count" or not n["unit"] and flat(dim["name"]).lower() in words or q.dims and re.match(r"\s*(?:groups|の?(?:店|校|館|路線|地域|地区|部門|支店|区|品目|種類|家|个))", s[n["b"]:]):
                        out.append(({"op": "n", "of": "groups", "m": m, "dim": d}, "n", m))
        two_named = self._ratio(n, ctx, ranges, subjects, s) if kind == "level" and not gap else []
        return two_named + out

    def _ratio(self, n: dict, ctx: dict, ranges: dict, subjects: dict, s: str) -> list[tuple]:
        """Money per visitor, visitors per opening day: one measure divided by another."""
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
        for x, kind, m in tried:
            v = self.value(_freeze(x))
            if v is None:
                continue
            if kind == "times" and ctx and not self._turned(n, x, ctx):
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
        near = re.compile(r"(?:の|的)(?:[^、。,]{1,10}?(?:の|的))?\s?(?:約|およそ|约|大约)?$")          # 「8月の来場者数の約」
        for _a, b, (d, g) in reversed(ctx["groups"]):
            if b <= n["a"] and near.match(s[b:n["a"]]) and any(leaf.get("d", {}).get(str(d)) for leaf in leaves(x)):
                return x["b"].get("d", {}).get(str(d)) == [g] and x["a"].get("d", {}).get(str(d)) != [g]
        for p in reversed(ctx["periods"]):
            if p["b"] <= n["a"] and near.match(s[p["b"]:n["a"]]) and p["t"] and p["key"]:
                b = x["b"]
                return p["t"][0] % self.q.cycle == b["ts"][0] % self.q.cycle if b.get("ts") and self.q.cycle else b.get("t") == p["t"]
        return True

    def _same(self, n: dict, v: float, kind: str, m: int) -> bool:
        if kind in ("level", "diff") and n["kind"] == "level":
            unit, factor = self.units[m]
            v = v * factor
            w = n["v"] * (n["ufactor"] if n["unit"] and n["unit"] == unit or not unit else 1)
            step = n["step"] * (n["ufactor"] if n["unit"] and n["unit"] == unit or not unit else 1)
        else:
            w, step = n["v"], n["step"]
        if n["over"] or n["under"]:          # 「1万人超」, 「3割弱」: on the right side, and not far away
            wide = max(step, 10 ** (len(str(int(abs(w)))) - 1) * .1 if w else 0) * (1 if step >= 10 else 5)
            return w <= v <= w + wide if n["over"] else w - wide <= v <= w
        return abs(v - w) <= step * .5 + max(abs(v), 1) * 1e-9

    def _facts(self, n: dict, ctx: dict, subjects: dict, ranges: dict) -> list[tuple]:
        """The numbers that this chapter was built from, as far as they speak of the same group and period as the sentence."""
        out = []
        kinds = {"pct": "percent", "share": "percent", "times": "times", "rank": "rank", "streak": "run", "n": None, "r": "level", "val": "level", "per": "level", "diff": "level"}
        sets = [{str(k): sorted(v) for k, v in (g or {}).items()} for g in subjects["sets"]]
        spoken = [{str(d): [g]} for d, g in subjects["all"]] + sets
        periods = [p["t"] for p in ctx["periods"] if p["t"]]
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
                continue          # 「上位2つのA、B」 with other names than those of the calculation
            if any(d not in spoken and not (len(next(iter(d.values()))) > 1) for d in named) or not named and None not in subjects["sets"] and op in ("val", "per"):
                continue
            if named and op in ("val", "per", "pct") and parts[0]["d"] not in sets:
                continue
            times = [p.get("t") for p in parts if p.get("t")]
            told = [p["t"] for p in ctx["periods"] if p["t"] and (p["key"] and not p.get("inner") or p.get("span"))]
            if periods and times and (times[0] not in periods and (len(times) < 2 or times[1] not in periods) or len(times) > 1 and len(_once(told)) > 1 and any(t not in periods for t in times)):
                continue
            if not periods and times and ctx["carry"].get("spoken") and not any(t in ctx["carry"]["periods"] for t in times):
                continue          # the sentence before named another period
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
