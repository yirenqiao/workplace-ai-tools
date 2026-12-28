"""From findings to an article, without AI: fixed sentences, charts, and the expression behind every number that is written.

A chapter is a heading, a chart and two to four steps. Every step is a paragraph and a state of the chart; while the reader scrolls,
the chart moves from one state to the next.
"""
from __future__ import annotations

import re

from . import find
from .calc import Cube
from .find import per, two, val
from .words import Words


MONEY = re.compile(r"sales|revenue|cost|amount|profit|\bbills?\b|takings|turnover|income|spend|expenditure|donations|fees|売上|金額|料金|費|収入|代金|原価|利益|费|销售额|营业额|金额", re.I)


class Pen:
    """Writes numbers and remembers what they are."""

    def __init__(self, q: Cube, w: Words):
        self.q, self.w, self.facts = q, w, []

    def n(self, x: dict, form: str = "level", unit: str | None = None) -> str:
        v = self.q.value(x)
        if v is None:
            raise Missing
        self.facts.append(x)
        return self.w.number(v, form, self.q.measures[_measure(x)]["unit"] if unit is None and form == "level" else unit or "")

    def what(self, m: int) -> str:
        return self.w.low(self.q.measures[m]["name"])

    def kind(self, m: int) -> str:
        return ".mean" if self.q.measures[m]["agg"] == "mean" else ""

    def percent(self, m: int) -> bool:
        return self.q.measures[m]["unit"] in ("%", "％")

    def change(self, m: int, later: dict, earlier: dict, style: str = "phrase", base: str = "") -> str:
        """rose by 12.3%, fell by 3.2 percentage points, rose to 2.4 times the earlier figure"""
        a, b = self.q.value(later), self.q.value(earlier)
        if a is None or b is None or not b and not self.percent(m):
            raise Missing
        way = "up" if a >= b else "down"
        if self.percent(m):
            return self.w(f"{style}.{way}.points", n=self.n(two("diff", later, earlier), "points"), base=base)
        if a >= 2 * b > 0:
            return self.w(f"{style}.{way}.times", n=self.n(two("times", later, earlier), "times"), base=base)
        return self.w(f"{style}.{way}{self.kind(m)}", n=self.n(two("pct", later, earlier), "pct"), base=base)

    def more(self, m: int, later: dict, earlier: dict, base: str) -> str:
        """12.3% lower than a year earlier"""
        return self.change(m, later, earlier, "than", base)

    def difference(self, m: int, later: dict, earlier: dict) -> str:
        return self.n(two("diff", later, earlier), "points" if self.percent(m) else "level", self.q.measures[m]["unit"]).lstrip("−")

    def span(self, t: list[int]) -> str:
        return self.w.span(self.q.times, t)

    def when(self, **t: int | list[int] | None) -> dict:
        """For every period its name and the form with a preposition: t="June 2025", on_t="in June 2025". The preposition differs: on 3 June, from April to June."""
        out = {}
        for name, x in t.items():
            pair = [x, x] if isinstance(x, int) else x
            out[name] = self.span(pair) if pair else ""
            out[f"on_{name}"] = self.w.during(self.q.times, pair) if pair else ""
        return out

    def adj(self, name: str, m: int) -> str:
        return self.w(f"adj.{name}{self.kind(m)}")


class Missing(Exception):
    """A cell that the sentence needs is empty: the sentence is left out."""


def _measure(x: dict) -> int:
    return x["m"] if "m" in x else _measure(x["a"])


# ---------------------------------------------------------------- the charts
def _axis(q: Cube, w: Words) -> dict:
    return {"times": [w.period(t, True) for t in q.times], "full": [w.period(t) for t in q.times]}


def lines(q: Cube, w: Words, m: int, series: list[tuple[str, dict]]) -> dict:
    data = [{"name": name, "values": q.line(m, d)} for name, d in series]
    return {"type": "line", **_axis(q, w), "unit": q.measures[m]["unit"], "series": data, "zero": _from_zero([v for s in data for v in s["values"] if v is not None])}


def _from_zero(v: list[float]) -> bool:
    return not v or min(v) < 0 or (max(v) - min(v)) > .3 * max(v)


def groups_chart(q: Cube, m: int, d: int, a, b, w: Words, most: int = 14) -> dict:
    """One bar per group, for one or two stretches of time."""
    names = q.dims[d]["groups"]
    rows = [{"name": names[g], "g": g, "a": q.value(val(m, a, {str(d): [g]})) if a else None, "b": q.value(val(m, b, {str(d): [g]}))} for g in range(len(names))]
    rows = [r for r in rows if r["b"] is not None or r["a"] is not None]
    rows.sort(key=lambda r: -(r["b"] or 0))
    cut = len(rows) - most
    if cut > 0:          # the smallest stays in the picture: the text speaks of it
        rows[most - 1] = rows[-1]
    return {"type": "bars", "unit": q.measures[m]["unit"], "rows": rows[:most], "more": max(0, cut), "a": w.span(q.times, a) if a else "", "b": w.span(q.times, b) if b else ""}


# ---------------------------------------------------------------- the chapters
def chapter(q: Cube, w: Words, f: dict) -> dict | None:
    pen = Pen(q, w)
    made = globals()[f"_{f['kind']}"](q, w, pen, f)
    steps = []
    for make, state, *fixed in made["steps"]:
        try:
            steps.append({"text": make(), "state": state, **({"fixed": True} if fixed else {})})          # fixed: how to read the chart; the model must not touch it
        except Missing:
            continue
    if len(steps) < 2:
        return None
    try:
        head, short = made["head"](), made["short"]()
    except Missing:
        return None
    subject = [[f["dim"], f["g"]], *([[f["dim2"], f["g2"]]] if "g2" in f else [])] if f.get("dim") is not None and "g" in f else []
    ask = w(f"story.ask.{f['kind']}", **made.get("ask", {})) if w.has(f"story.ask.{f['kind']}") else ""
    return {"kind": f["kind"], "on": True, "head": head, "short": short, "steps": steps, "chart": made["chart"], "facts": _unique(pen.facts), "subject": subject + ([[f["dim"], f["h"]]] if "h" in f else []), "ask": ask, "score": round(f["score"], 3)}


def _unique(facts: list[dict]) -> list[dict]:
    out: list[dict] = []
    for x in facts:
        if x not in out:
            out.append(x)
    return out


def _about(q: Cube, w: Words, p: Pen, f: dict) -> dict:
    """Who and what a chapter speaks of: "Dunmere", "sales", "Dunmere sales" """
    what = p.what(f["m"])
    if "g2" in f:
        who = w("story.both", a=q.dims[f["dim"]]["groups"][f["g"]], b=q.dims[f["dim2"]]["groups"][f["g2"]])
    else:
        who = q.dims[f["dim"]]["groups"][f["g"]] if f.get("dim") is not None else w("story.whole")
    whole = f.get("dim") is None
    return {"who": who, "what": what, "whose": what if whole and p.kind(f["m"]) and w.lang == "en" else w.whose(what, who, whole), "whos": w.possessive(who)}


def _overall(q, w, p, f):
    m, A, B = f["m"], f["A"], f["B"]
    a, b, line, wide = val(m, A), val(m, B), q.line(m), A[1] > A[0]
    known = [i for i, v in enumerate(line) if v is not None]
    hi, lo = max(known, key=lambda i: line[i]), min(known, key=lambda i: line[i])
    flat = abs(f["change"]) < (1 if p.percent(m) else 3)
    way = "flat" if flat else "up" if f["change"] > 0 else "down"
    at = {"what": p.what(m), **p.when(A=A, B=B, hi=hi, lo=lo)}
    first = f"story.overall.first{'.sum' if wide and q.measures[m]['agg'] == 'sum' else '.mean' if wide and q.measures[m]['agg'] == 'mean' else ''}"
    record = ".record" if hi == q.n - 1 and q.n >= 8 else ""
    chart = lines(q, w, m, [(p.what(m), {})])
    return {"chart": chart,
            "head": lambda: w(f"story.overall.head.{way}", **at, change=p.change(m, b, a)),
            "short": lambda: w("story.overall.short.flat", **at) if flat else w("story.overall.short", **at, change=p.change(m, b, a), noun=p.change(m, b, a, "noun")),
            "steps": [(lambda: w(first, **at, t=at["A"], on_t=at["on_A"], v=p.n(a)), {"upto": A[1], "span": A}),
                      (lambda: w("story.overall.range" + record, **at, most=p.adj("most", m), least=p.adj("least", m), hv=p.n(val(m, [hi, hi])), lv=p.n(val(m, [lo, lo]))), {"marks": [[0, hi], [0, lo]]}),
                      (lambda: w("story.overall.last" + (".flat" if flat else ""), **at, t=at["B"], on_t=at["on_B"], v=p.n(b), change=p.change(m, b, a), more=p.more(m, b, a, at["on_A"])), {"span": B, "marks": [[0, B[1]]], "ghost": A})]}


def _base(q, w, k):
    """What a sudden change is compared with."""
    if q.cycle and k >= q.cycle and q.n >= 2 * q.cycle and find.season(q, q.line(q.main)):
        return k - q.cycle, w("base.yoy"), True
    return k - 1, w(f"base.prev.{q.grain}"), False


def _break(q, w, p, f):
    m, k = f["m"], f["k"]
    d = {str(f["dim"]): [f["g"]]} if f["dim"] is not None else {}
    size = min(6 if q.n >= 12 else 3, k)
    size2 = min(6 if q.n >= 12 else 3, q.n - k)
    before, after = [k - size, k - 1], [k, k + size2 - 1]
    base, base_name, yearly = _base(q, w, k)
    way = "up" if f["up"] else "down"
    pre, post, at = per(m, before, d), per(m, after, d), val(m, [k, k], d)
    series = _around(q, w, f)
    me = next(i for i, s in enumerate(series) if s[1] == d)
    count = lambda t: p.n({"op": "n", "of": "times", "m": m, "t": t}, "count", w(f"time.unit.{q.grain}"))          # noqa: E731
    stays = lambda: abs((q.value(post) or 0) - (q.value(pre) or 0)) >= .5 * abs(f["post"] - f["pre"]) if "post" in f else True          # noqa: E731
    params = {**_about(q, w, p, f), **p.when(t=k, prev=k - 1, base=base), "each": w(f"time.each.{q.grain}")}
    mean = "" if q.measures[m]["agg"] == "sum" else ".mean"
    return {"chart": lines(q, w, m, series), "ask": params,
            "head": lambda: w(f"story.break.head.{way}{p.kind(m)}", **params), "short": lambda: w(f"story.break.short.{way}{p.kind(m)}", **params),
            "steps": [(lambda: w("story.break.last_year", **params, v=p.n(val(m, [base, base], d))), {"focus": [me], "upto": k - 1, "marks": [[me, base]]}) if yearly else
                      (lambda: w("story.break.before" + mean, **params, n=count(before), v=p.n(pre)), {"focus": [me], "upto": k - 1, "avg": [me, *before]}),
                      (lambda: w(f"story.break.at.{way}{p.kind(m)}", **{**params, "base": base_name}, v=p.n(at), more=p.more(m, at, val(m, [base, base], d), base_name)), {"focus": [me], "marks": [[me, k], [me, base]], "upto": k}),
                      *([(lambda: w("story.break.after.yearly", **params, n=count(after), change=p.change(m, val(m, after, d), val(m, [i - q.cycle for i in after], d)), more=p.more(m, val(m, after, d), val(m, [i - q.cycle for i in after], d), base_name)), {"focus": [me], "span": after, "ghost": [i - q.cycle for i in after]}) if yearly else
                         (lambda: w("story.break.after" + (".stay" if stays() else "") + (mean if w.lang == "en" else ""), **params, n=count(after), v=p.n(post)), {"focus": [me], "avg": [me, *after]})] if size2 >= 2 else [])]}


def _around(q, w, f, most=5):
    """The line that the chapter is about, with a few others behind it for comparison."""
    if f.get("dim") is None:
        return [(q.measures[f["m"]]["name"], {})]
    names, d = q.dims[f["dim"]]["groups"], f["dim"]
    want = [f["g"], *([f["h"]] if "h" in f else [])]
    want += [g for g in range(len(names)) if g not in want and names[g] != "—"][:max(0, most - len(want))]
    return [(names[g], {str(d): [g]}) for g in sorted(want)]


def _spike(q, w, p, f):
    m, k = f["m"], f["k"]
    d = {str(f["dim"]): [f["g"]]} if f["dim"] is not None else {}
    if "g2" in f:
        d[str(f["dim2"])] = [f["g2"]]
    size = min(6 if q.n >= 12 else 3, k)
    before, way = [k - size, k - 1], "up" if f["up"] else "down"
    params = {**_about(q, w, p, f), **p.when(t=k, prev=k - 1, next=k + 1), "each": w(f"time.each.{q.grain}")}
    series = _around(q, w, f) if "g2" not in f else [(q.dims[f["dim2"]]["groups"][h] if h != f["g2"] else params["who"], d | {str(f["dim2"]): [h]}) for h in range(min(6, len(q.dims[f["dim2"]]["groups"])))]
    if "g2" in f and f["g2"] >= 6:
        series.append((params["who"], d))
    me = next(i for i, s in enumerate(series) if s[1] == d)
    pre, at, base = per(m, before, d), val(m, [k, k], d), w(f"base.prev.{q.grain}")
    mean = "" if q.measures[m]["agg"] == "sum" else ".mean"
    return {"chart": lines(q, w, m, series), "ask": params,
            "head": lambda: w(f"story.spike.head.{way}{p.kind(m)}", **params), "short": lambda: w(f"story.spike.short.{way}", **params),
            "steps": [(lambda: w("story.break.before" + mean, **params, n=p.n({"op": "n", "of": "times", "m": m, "t": before}, "count", w(f"time.unit.{q.grain}")), v=p.n(pre)), {"focus": [me], "upto": k - 1, "avg": [me, *before]}),
                      (lambda: w("story.spike.at", **params, v=p.n(at), base=base, more=p.more(m, at, val(m, [k - 1, k - 1], d), base)), {"focus": [me], "marks": [[me, k]], "upto": k}),
                      (lambda: w("story.spike.after" + (".far" if abs((q.value(val(m, [k + 1, k + 1], d)) or 0) - (q.value(pre) or 0)) > .25 * abs(q.value(pre) or 0) else ""), **params, v=p.n(val(m, [k + 1, k + 1], d))), {"focus": [me], "marks": [[me, k], [me, k + 1]]})]}


def _overtake(q, w, p, f):
    m, k, d, a, b = f["m"], f["k"], str(f["dim"]), f["g"], f["h"]
    names = q.dims[f["dim"]]["groups"]
    A, B = find.windows(q)
    v = lambda g, t: val(m, t, {d: [g]})          # noqa: E731
    if A[1] >= k or (q.value(v(a, A)) or 0) >= (q.value(v(b, A)) or 0):
        A = next(([i, i] for i in range(k) if (q.value(v(a, [i, i])) or 0) < (q.value(v(b, [i, i])) or 0)), [0, 0])
    if B[0] < k or (q.value(v(a, B)) or 0) <= (q.value(v(b, B)) or 0):
        B = next([i, i] for i in range(q.n - 1, k - 1, -1) if (q.value(v(a, [i, i])) or 0) > (q.value(v(b, [i, i])) or 0))
    series = _around(q, w, f)
    ia, ib = (next(i for i, s in enumerate(series) if s[1] == {d: [g]}) for g in (a, b))
    params = {"a": names[a], "b": names[b], "what": p.what(m), **p.when(t=k, A=A, B=B), "most": p.adj("than_most", m)}
    return {"chart": lines(q, w, m, series), "ask": params,
            "head": lambda: w("story.overtake.head" + (".first" if f["first"] else ""), **params), "short": lambda: w("story.overtake.short", **params),
            "steps": [(lambda: w("story.overtake.before", **params, vb=p.n(v(b, A)), va=p.n(v(a, A))), {"focus": [ia, ib], "upto": max(A[1], 1), "marks": [[ia, A[1]], [ib, A[1]]]}),
                      (lambda: w("story.overtake.at", **params, va=p.n(v(a, [k, k])), vb=p.n(v(b, [k, k]))), {"focus": [ia, ib], "upto": k, "marks": [[ia, k], [ib, k]]}),
                      (lambda: w("story.overtake.after", **params, va=p.n(v(a, B)), vb=p.n(v(b, B)), gap=p.difference(m, v(a, B), v(b, B))), {"focus": [ia, ib], "marks": [[ia, B[1]], [ib, B[1]]]})]}


def _driver(q, w, p, f):
    m, A, B, d, g = f["m"], f["A"], f["B"], str(f["dim"]), f["g"]
    names, way = q.dims[f["dim"]]["groups"], "up" if f["up"] else "down"
    whole = two("diff", val(m, B), val(m, A))
    gap = lambda i: two("diff", val(m, B, {d: [i]}), val(m, A, {d: [i]}))          # noqa: E731
    deltas = {i: q.value(gap(i)) or 0 for i in range(len(names)) if names[i] != "—"}
    against = min((i for i in deltas if i != g), key=lambda i: deltas[i] * (1 if f["up"] else -1), default=None)
    opposite = against is not None and deltas[against] * (1 if f["up"] else -1) < 0 and abs(deltas[against]) > .04 * abs(q.value(whole))
    if not opposite:
        against = max((i for i in deltas if i != g), key=lambda i: abs(deltas[i]), default=None)
    rows = sorted(({"name": names[i], "g": i, "b": v, "a": None} for i, v in deltas.items()), key=lambda r: -abs(r["b"]))[:12]
    params = {**_about(q, w, p, f), "total": w.whose(p.what(m), "", True), **p.when(A=A, B=B)}
    share = two("share", gap(g), whole)
    over = f["part"] > 1
    third = {"story": "story.driver.against" if opposite else "story.driver.next", "way": "up" if against is not None and deltas[against] > 0 else "down"}
    return {"chart": {"type": "delta", "unit": q.measures[m]["unit"], "rows": rows, "more": max(0, len(deltas) - 12), "total": q.value(whole), "a": p.span(A), "b": p.span(B)}, "ask": params,
            "head": lambda: w(f"story.driver.head{'.over' if over else ''}.{way}", **params, share="" if over else p.n(share, "share")), "short": lambda: w("story.driver.short.over" if over else f"story.driver.short.{way}", **params, share="" if over else p.n(share, "share")),
            "steps": [(lambda: w("story.driver.whole", **params, change=w(f"phrase.{way}{p.kind(m)}", n=p.difference(m, val(m, B), val(m, A)))), {}),
                      (lambda: w(f"story.driver.who{'.over' if over else ''}.{way}", **params, v=p.n(gap(g)).lstrip("−"), share="" if over else p.n(share, "share")), {"focus": [names[g]]}),
                      *([(lambda: w(third["story"], **params, other=names[against], change=w(f"phrase.{third['way']}{p.kind(m)}", n=p.n(gap(against)).lstrip("−"))), {"focus": [names[g], names[against]]})] if against is not None and deltas[against] else [])]}


def _opposite(q, w, p, f):
    m, A, B, d, g = f["m"], f["A"], f["B"], str(f["dim"]), f["g"]
    names, way = q.dims[f["dim"]]["groups"], "up" if f["up"] else "down"
    a, b = val(m, A, {d: [g]}), val(m, B, {d: [g]})
    params = {**_about(q, w, p, f), **p.when(A=A, B=B), "dim": q.dims[f["dim"]]["name"], "dims": w.plural(q.dims[f["dim"]]["name"])}
    return {"chart": groups_chart(q, m, f["dim"], A, B, w), "ask": params,
            "head": lambda: w(f"story.opposite.head{'.alone' if f['alone'] else ''}.{way}{p.kind(m)}", **params), "short": lambda: w(f"story.opposite.short.{way}{p.kind(m)}", **params),
            "steps": [(lambda: w("story.opposite.whole", **params, change=p.change(m, val(m, B), val(m, A))), {"show": "a"}),
                      (lambda: w("story.opposite.who", **params, a=p.n(a), b=p.n(b), change=p.change(m, b, a)), {"show": "b", "focus": [names[g]]}),
                      *([(lambda: w(f"story.opposite.alone.{way}{p.kind(m)}", **params, n=p.n({"op": "n", "of": "groups", "m": m, "dim": f["dim"]}, "count", "")), {"show": "b", "focus": [names[g]]})] if f["alone"] else [])]}


def _share(q, w, p, f):
    m, A, B, d, g = f["m"], f["A"], f["B"], str(f["dim"]), f["g"]
    names, way = q.dims[f["dim"]]["groups"], "up" if f["up"] else "down"
    a, b = (two("share", val(m, t, {d: [g]}), val(m, t)) for t in (A, B))
    params = {**_about(q, w, p, f), **p.when(A=A, B=B)}
    return {"chart": {"type": "squares", "name": names[g], "a": q.value(a), "b": q.value(b), "la": p.span(A), "lb": p.span(B)}, "ask": params,
            "head": lambda: w(f"story.share.head.{way}", **params, a=p.n(a, "share"), b=p.n(b, "share")), "short": lambda: w(f"story.share.short.{way}", **params, b=p.n(b, "share")),
            "steps": [(lambda: w("story.share.before", **params, v=p.n(a, "share")), {"show": "a"}),
                      (lambda: w(f"story.share.after.{way}", **params, v=p.n(b, "share"), gap=p.n(two("diff", b, a), "points")), {"show": "b"}),
                      (lambda: w("story.share.itself", **params, a=p.n(val(m, A, {d: [g]})), b=p.n(val(m, B, {d: [g]})), change=p.change(m, val(m, B, {d: [g]}), val(m, A, {d: [g]}))), {"show": "b"})]}


def _peak(q, w, p, f, low=False):
    m, k, line = f["m"], f["k"], q.line(f["m"])
    pick = min if low else max
    known = [i for i, v in enumerate(line) if v is not None]
    top = pick(known, key=lambda i: line[i])
    kind = "valley" if low else "peak"
    last = q.n - 1
    first = 0
    if q.cycle and q.n > 2 * q.cycle:          # the same month of the year, or the season would be the story
        first, last = k % q.cycle, k + (q.n - 1 - k) // q.cycle * q.cycle
        if first == k or last == k:
            first, last = 0, q.n - 1
    params = {"what": p.what(m), **p.when(t=k, first=first, last=last)}
    return {"chart": lines(q, w, m, [(p.what(m), {})]), "ask": params,
            "head": lambda: w(f"story.{kind}.head{p.kind(m)}", **params), "short": lambda: w(f"story.{kind}.short", **params),
            "steps": [(lambda: w("story.peak.before", **params, v=p.n(val(m, [first, first]))), {"upto": max(first, 1), "marks": [[0, first]]}),
                      (lambda: w(f"story.{kind}.at" + (".top" if top == k else ""), **params, most=p.adj("least" if low else "most", m), v=p.n(val(m, [k, k]))), {"upto": k, "marks": [[0, first], [0, k]]}),
                      (lambda: w("story.peak.after", **params, v=p.n(val(m, [last, last])), more=p.more(m, val(m, [last, last]), val(m, [k, k]), params["on_t"])), {"marks": [[0, k], [0, last]]})]}


def _valley(q, w, p, f):
    return _peak(q, w, p, f, True)


def _months(w: Words, key: str) -> dict:
    """The first and the last month of a quarter, for tables that call it by them"""
    months, k = w("time.months").split(","), (int(key[-1]) - 1) * 3 + (3 if key.startswith("FY") else 0)
    return {"first": months[k % 12], "last": months[(k + 2) % 12]}


def _season(q, w, p, f):
    m, c = f["m"], q.cycle
    d = {str(f["dim"]): [f["g"]]} if "g" in f else {}
    ts = lambda h: [i for i in range(q.n) if i % c == h]          # noqa: E731
    hi, lo = ({**per(m, [0, 0], d), "ts": ts(h)} for h in (f["high"], f["low"]))
    for x in (hi, lo):
        x.pop("t")
    name = lambda h: w.period(f"M{int(q.times[h][5:7]):02d}") if q.grain == "month" else w(f"time.{q.grain}.name", n=q.times[h][-1], **_months(w, q.times[h]))          # noqa: E731
    params = {"what": _about(q, w, p, f)["whose"] if d else p.what(m), "hi": name(f["high"]), "lo": name(f["low"]), "most": p.adj("most", m), "least": p.adj("least", m)}
    rows, line = [], q.line(m, d)
    for i in range(0, q.n, c):
        rows.append({"name": w.span(q.times, [i, min(q.n, i + c) - 1]), "values": line[i:i + c] + [None] * (c - len(line[i:i + c]))})
    return {"chart": {"type": "heat", "unit": q.measures[m]["unit"], "cols": [name(h) for h in range(c)], "rows": rows},
            "head": lambda: w("story.season.head" + p.kind(m), **params), "short": lambda: w("story.season.short", **params),
            "steps": [(lambda: w("story.season.high", **params, v=p.n(hi)), {"focus": [f["high"]]}),
                      (lambda: w("story.season.low", **params, v=p.n(lo), times=p.n(two("times", hi, lo), "times")), {"focus": [f["high"], f["low"]]}),
                      (lambda: w("story.season.note"), {}, True)]}


def _apart(q, w, p, f):
    m, o, A, B = f["m"], f["o"], f["A"], f["B"]
    way = "up" if f["up"] else "down"
    base = [[(q.value({"op": "share", "a": val(k, [i, i]), "b": val(k, A) if q.measures[k]["agg"] != "sum" else per(k, A)})) for i in range(q.n)] for k in (m, o)]
    params = {"what": p.what(m), "other": p.what(o), **p.when(A=A, B=B)}
    if MONEY.search(q.measures[o]["name"]) and not MONEY.search(q.measures[m]["name"]):          # money per piece, never pieces per pound
        top, under = o, m
    else:
        top, under = m, o
    ratio, unit, each = (lambda t: two("times", val(top, t), val(under, t))), q.measures[top]["unit"], q.measures[under]["unit"]          # noqa: E731
    one = w.singular(p.what(under))          # "visitors" -> per visitor; a weight has no singular: per kg
    params |= {"num": p.what(top), "den": p.what(under), "one": one if one != p.what(under) or not each else each}
    both = q.measures[m]["agg"] == q.measures[o]["agg"] == "sum" and (each or one != p.what(under)) and not MONEY.search(params["den"]) and (q.value(ratio(B)) or 0) >= .1
    return {"chart": {"type": "line", **_axis(q, w), "unit": "", "index": p.span(A), "series": [{"name": p.what(m), "values": base[0]}, {"name": p.what(o), "values": base[1]}], "zero": False}, "ask": params,
            "head": lambda: w(f"story.apart.head.{way}", **params), "short": lambda: w(f"story.apart.short.{way}", **params),
            "steps": [(lambda: w("story.apart.one", **params, change=p.change(m, val(m, B), val(m, A))), {"focus": [0]}),
                      (lambda: w("story.apart.two", **params, change=p.change(o, val(o, B), val(o, A))), {"focus": [0, 1], "marks": [[0, q.n - 1], [1, q.n - 1]]}),
                      *([(lambda: w("story.apart.each", **params, unit=each, a=p.n(ratio(A), "level", unit), b=p.n(ratio(B), "level", unit)), {"focus": [0, 1], "marks": [[0, q.n - 1], [1, q.n - 1]]})] if both else [])]}


def _rank(q, w, p, f):
    m, d, t, order = f["m"], str(f["dim"]), f["t"], f["order"]
    names, additive = q.dims[f["dim"]]["groups"], q.measures[m]["agg"] != "mean"
    one = lambda *g: val(m, t, {d: list(g)})          # noqa: E731
    params = {"who": names[order[0]], "last": names[order[-1]], "what": p.what(m), "most": p.adj("most", m), "least": p.adj("least", m), "in": w("story.in", t=p.span(t)) if t else "", **p.when(t=t), "dim": q.dims[f["dim"]]["name"]}
    few = order[:f["few"]]
    share = lambda *g: two("share", one(*g), val(m, t))          # noqa: E731
    return {"chart": groups_chart(q, m, f["dim"], None, t, w), "ask": params,
            "head": lambda: w("story.rank.head", **params, share=p.n(share(order[0]), "share")) if additive else w("story.rank.head.mean", **params),
            "short": lambda: w("story.rank.short", **params, share=p.n(share(order[0]), "share")) if additive else w("story.rank.short.mean", **params),
            "steps": [(lambda: w("story.rank.top" + ("" if additive else ".mean"), **params, v=p.n(one(order[0])), share=p.n(share(order[0]), "share") if additive else ""), {"show": "b", "focus": [names[order[0]]]}),
                      (lambda: w("story.rank.bottom", **params, v=p.n(one(order[-1])), times=p.n(two("times", one(order[0]), one(order[-1])), "times")) if not p.percent(m) else w("story.rank.bottom.points", **params, v=p.n(one(order[-1])), gap=p.difference(m, one(order[0]), one(order[-1]))), {"show": "b", "focus": [names[order[0]], names[order[-1]]]}),
                      *([(lambda: w("story.rank.few", **params, n=len(few), names=w.listing([names[g] for g in few]), share=p.n(share(*few), "share")), {"show": "b", "focus": [names[g] for g in few]})] if additive and len(few) > 1 else [])]}


def _relation(q, w, p, f):
    m, o, d, t = f["m"], f["o"], str(f["dim"]), f["t"]
    names = q.dims[f["dim"]]["groups"]
    at = lambda k, g: q.value(val(k, t, {d: [g]}))          # noqa: E731
    points = [{"name": names[g], "x": at(o, g), "y": at(m, g)} for g in range(len(names)) if at(m, g) is not None and at(o, g) is not None]
    top = max(range(len(names)), key=lambda g: at(m, g) if at(m, g) is not None else -1e99)
    dim = q.dims[f["dim"]]["name"]
    params = {"what": p.what(m), "other": p.what(o), "dim": dim, "one": w.singular(w.low(dim)), "who": names[top]}
    way = "up" if f["r"] > 0 else "down"
    params |= {"more": w.degree(p.what(o), q.measures[o]["unit"], True), "then": w.degree(p.what(m), q.measures[m]["unit"], f["r"] > 0)}
    x = {"op": "r", "m": m, "m2": o, "dim": f["dim"], **({"t": list(t)} if t else {})}
    return {"chart": {"type": "dots", "points": points, "xname": p.what(o), "yname": p.what(m), "xunit": q.measures[o]["unit"], "unit": q.measures[m]["unit"]},
            "head": lambda: w(f"story.relation.head.{way}", **params), "short": lambda: w(f"story.relation.short.{way}", **params),
            "steps": [(lambda: w("story.relation.top" + p.kind(m), **params, v=p.n(val(m, t, {d: [top]})), x=p.n(val(o, t, {d: [top]}))), {"focus": [names[top]]}, True),
                      (lambda: w("story.relation.r", **params, r=p.n(x, "r")), {"trend": True}, True),
                      (lambda: w("story.relation.care", **params), {"trend": True}, True)]}


# ---------------------------------------------------------------- the article
def compose(q: Cube, w: Words, most: int = 7, spare: int = 6) -> dict:
    """The article: title, lead, key figures and chapters. What was found but not chosen comes along switched off."""
    w = w.like(q.table)
    found = find.findings(q)
    chosen = find.choose(found, most)
    picked = [c for f in chosen if (c := chapter(q, w, f))]
    for f in found:
        if spare and f not in chosen and (c := chapter(q, w, f)):
            picked.append({**c, "on": False})
            spare -= 1
    used = [c for c in picked if c["on"]]
    p = Pen(q, w)
    whole = next((c for c in used if c["kind"] == "overall"), None)
    best = max((c for c in used if c is not whole), key=lambda c: c["score"], default=None)
    if whole and best:
        title = w("story.title.two", a=whole["short"], b=best["short"])
    elif whole or best:
        title = (whole or best)["head"]
    else:
        title = w("story.title.none", what=q.measures[q.main]["name"])
    lead, figures = [], []
    f = next((f for f in found if f["kind"] == "overall"), None)
    if f:
        m, A, B = f["m"], f["A"], f["B"]
        try:
            lead.append(w("story.lead.time", what=p.what(m), **p.when(A=A, B=B), a=p.n(val(m, A)), b=p.n(val(m, B)), change=p.change(m, val(m, B), val(m, A)), noun=p.change(m, val(m, B), val(m, A), "noun")))
            figures.append({"label": w("story.figure.last", what=p.what(m), t=p.span(B)), "text": p.n(val(m, B))})
            figures.append({"label": w("story.figure.change", what=p.what(m), A=p.span(A), B=p.span(B)), "text": p.change(m, val(m, B), val(m, A), "noun")})
        except Missing:
            pass
    if best:
        head = best["head"][0].lower() + best["head"][1:] if w.lang == "en" and re.match(r"(?:An?|The|Only|Every|Overall)\b", best["head"]) else best["head"]          # it follows a colon
        lead.append(w("story.lead.best" if lead else "story.lead.only", head=head))
    for i, c in enumerate(picked):
        c["id"] = f"c{i + 1}"
    return {"title": title, "lead": w("story.gap").join(lead) or w("story.lead.none", n=w.number(len(q.cells[q.main]), "count")), "figures": figures,
            "facts": _unique([*p.facts, *(x for c in (whole, best) if c for x in c["facts"])]), "chapters": picked}
