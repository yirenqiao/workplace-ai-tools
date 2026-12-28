"""What in this table is worth telling? Plain rules; every finding has a score, and the best ones become chapters.

Seasons are respected: with two or more years of months, years are compared with years, and jumps are looked for after the usual
pattern of the months was taken out. The thresholds were set with the data sets in tests/tables/a and measured once with tests/tables/b.
"""
from __future__ import annotations

import math
import re
from statistics import median

from .calc import OTHER, Cube, correlation


def val(m: int, t=None, d=None) -> dict:
    return {"op": "val", "m": m, **({"t": list(t)} if t else {}), "d": d or {}}


def per(m: int, t, d=None) -> dict:
    return {**val(m, t, d), "op": "per"}


def two(op: str, a: dict, b: dict) -> dict:
    return {"op": op, "a": a, "b": b}


def windows(q: Cube) -> tuple[list[int], list[int]]:
    """The first and the last stretch that can be compared fairly."""
    n, c = q.n, q.cycle
    if c and n >= 2 * c:
        return [0, c - 1], [n - c, n - 1]
    if c == 12 and n > 13:          # the same months of two years
        k = n - 12
        return [0, k - 1], [12, n - 1]
    if q.grain in ("year", "fiscal", "quarter", "half") or n < 6:
        return [0, 0], [n - 1, n - 1]
    k = min({"day": 7, "week": 4}.get(q.grain, 3), n // 3)
    return [0, k - 1], [n - k, n - 1]


def season(q: Cube, line: list) -> list[float] | None:
    """How far each month of the year usually is from the level around it."""
    c = q.cycle
    if not c or q.n < 2 * c or any(v is None for v in line) or min(line) < 0 or not sum(line):
        return None
    ratios: list[list[float]] = [[] for _ in range(c)]
    for i, v in enumerate(line):
        lo = max(0, min(i - c // 2, q.n - c))
        base = sum(line[lo:lo + c]) / c
        if base:
            ratios[i % c].append(v / base)
    if any(not r for r in ratios):
        return None
    f = [median(r) for r in ratios]
    mean = sum(f) / c
    return [x / mean for x in f] if mean else None


def smooth(q: Cube, line: list) -> list:
    f = season(q, line)
    if not f:
        return line
    if min(f) < .25:          # nothing at all in some months: no jump can be told from the season there
        return [None] * len(line)
    return [v / f[i % q.cycle] for i, v in enumerate(line)]


def noise(y: list[float]) -> float:
    steps = [abs(b - a) for a, b in zip(y, y[1:])]
    return 1.4826 * median(steps) / math.sqrt(2) if steps else 0


def jump(y: list, soft: bool = False) -> dict | None:
    """The clearest sudden change of a line: {k, pre, post, z, stays}"""
    if len(y) < 5 or any(v is None for v in y):
        return None
    level = sum(abs(v) for v in y) / len(y)
    if not level:
        return None
    sigma, best = max(noise(y), level * .015), None
    w = 6 if len(y) >= 12 else 3
    for k in range(1, len(y)):
        pre, post = y[max(0, k - w):k], y[k:k + w]
        a, b = median(pre), median(post)
        step = y[k] - y[k - 1]
        if len(post) >= 2 and len(pre) >= 2 and (len(y) < 12 or len(post) >= 3 or abs(b - a) > 6 * sigma) and abs(b - a) > 0 and step * (b - a) > 0 and abs(step) >= .55 * abs(b - a):
            before = abs(pre[-1] - pre[0]) if len(pre) > 1 else 0          # a line that was on its way already does not jump
            z = (abs(b - a) - before * .5) / sigma / math.sqrt(1 / len(pre) + 1 / len(post)) / 1.6
            if best is None or z > best["z"]:
                best = {"k": k, "pre": a, "post": b, "z": z, "stays": True}
        near = [*y[max(0, k - 3):k], *y[k + 1:k + 4]]
        if 0 < k < len(y) - 1 and len(near) >= 4:          # up and back again at once
            m = median(near)
            d = y[k] - m
            back = max(abs(y[k - 1] - m), abs(y[k + 1] - m))
            z = abs(d) / sigma / 1.6
            if back < .45 * abs(d) and (best is None or z > best["z"] * .9) and z > 3:
                best = {"k": k, "pre": m, "post": y[k], "z": z, "stays": False}
    return best


def _pct(a: float | None, b: float | None) -> float | None:
    return (a - b) / abs(b) * 100 if a is not None and b else None


def findings(q: Cube) -> list[dict]:
    m, out = q.main, []
    additive = q.measures[m]["agg"] != "mean"
    dims = range(len(q.dims))
    if q.n >= 3:
        A, B = windows(q)
        line = q.line(m)
        out += _whole(q, m, line, A, B)
        out += _jumps(q, m, line, additive)
        for o in range(len(q.measures)):
            if o != m and not q.measures[o]["count"]:
                out += [{**f, "score": f["score"] - .12} for f in _jumps(q, o, q.line(o), q.measures[o]["agg"] != "mean", False) if f["score"] > .6]
        for d in dims:
            out += _compare(q, m, d, A, B, additive)
            out += _overtakes(q, m, d)
        out += _season(q, m, line)
        if not any(f["kind"] == "season" for f in out):          # the whole hides it, but one group has its season
            for d in dims:
                small = [f | {"dim": d, "g": g, "score": f["score"] - .06} for g in range(min(20, len(q.dims[d]["groups"]))) for f in _season(q, m, q.line(m, {str(d): [g]}))]
                if small and len(small) <= max(1, len(q.dims[d]["groups"]) // 2):
                    out.append(max(small, key=lambda f: f["score"]))
        out += _crossed(q, m, line, out)
        out += _apart(q, m, A, B)
        now = B
    else:
        now = [0, q.n - 1] if q.n else None
    for f in out:          # "Trading" is only the sum of the café and the shop, which say more
        if f.get("dim") is not None and q.dims[f["dim"]]["name"] == "Section":
            f["score"] -= .15
    for d in dims:
        out += _ranking(q, m, d, now, additive)
    out += _relation(q, m, now)
    rate = next((o for o in range(len(q.measures)) if q.measures[o]["agg"] == "mean"), None)
    if q.n < 3 and additive and rate is not None:          # places side by side: the large ones have more of everything, a rate says more
        for d in dims:
            if len(q.dims[d]["groups"]) >= 5:
                out += [{**f, "score": f["score"] + .1} for f in _ranking(q, rate, d, now, False)]
        out += [{**f, "score": f["score"] + .12} for f in _relation(q, rate, now)]
    return sorted(out, key=lambda f: -f["score"])


def _whole(q: Cube, m: int, line: list, A: list, B: list) -> list[dict]:
    a, b = q.value(val(m, A)), q.value(val(m, B))
    if a is None or b is None:
        return []
    points = q.measures[m]["unit"] in ("%", "％")
    change = b - a if points else _pct(b, a)
    out = [{"kind": "overall", "score": 1, "m": m, "A": A, "B": B, "change": change or 0, "points": points}]
    y = [v for v in smooth(q, line)]
    if None not in y and len(y) >= 5:
        for sign, kind in ((1, "peak"), (-1, "valley")):
            w = [sign * v for v in ([sum(y[max(0, i - 1):i + 2]) / len(y[max(0, i - 1):i + 2]) for i in range(len(y))] if len(y) >= 12 else y)]
            k = max(range(len(w)), key=lambda i: w[i])
            if 1 <= k <= len(w) - 2 or 0 < k < len(w) - 1:
                k = max(range(max(0, k - 2), min(len(y), k + 3)), key=lambda i: sign * y[i])
            edge = 2 if len(y) >= 8 else 1
            if not edge <= k <= len(y) - 1 - edge:
                continue
            ends = [median(y[:3]) if len(y) >= 12 else y[0], median(y[-3:]) if len(y) >= 12 else y[-1]]
            top = y[k]
            if len(y) >= 12:
                top = median(y[max(0, k - 1):k + 2])
            swing = min(sign * (top - e) for e in ends) / max(abs(top), 1e-9) * 100
            spike = jump(y)
            if swing >= 9 and swing * abs(top) / 100 > (3 if len(y) >= 12 else 2) * noise(y) and not (spike and not spike["stays"] and abs(spike["k"] - k) <= 1):
                out.append({"kind": kind, "score": .62 + min(.3, swing / 60), "m": m, "k": k, "swing": swing})
    return out


def _jumps(q: Cube, m: int, line: list, additive: bool, inside: bool = True) -> list[dict]:
    level = sum(abs(v) for v in line if v is not None) / max(1, sum(v is not None for v in line))
    whole, out = None, []
    if q.n < 5 or not level:
        return []
    for d, g in [(None, None), *((d, g) for d in range(len(q.dims) if inside else 0) for g in range(min(40, len(q.dims[d]["groups"]))))]:
        name = q.dims[d]["groups"][g] if d is not None else ""
        if name == "—":
            continue
        y = smooth(q, q.line(m, {str(d): [g]})) if d is not None else smooth(q, line)
        j = jump(y)
        if not j or j["z"] < (3.2 if j["stays"] else 4):
            continue
        rel = abs(j["post"] - j["pre"]) / max(abs(j["pre"]), .05 * level if additive else 1e-9)
        part = abs(j["post"] - j["pre"]) / level          # what it means for the whole
        floor = .12 if q.measures[m]["unit"] not in ("%", "％") else .08
        if rel < floor or additive and part < .01:
            continue
        if j["stays"] and j["k"] == q.n - 1:
            continue
        score = .38 + min(.3, rel * .45) + min(.2, part * (1.6 if additive else .5)) + min(.12, j["z"] / 100)
        f = {"kind": "break" if j["stays"] else "spike", "score": score, "m": m, "dim": d, "g": g, "k": j["k"], "up": j["post"] > j["pre"], "z": j["z"], "pre": j["pre"], "post": j["post"], "size": j["post"] - j["pre"]}
        if d is None:
            whole = f
        else:
            others = [v for g2 in range(len(q.dims[d]["groups"])) if g2 != g and (v := jump(smooth(q, q.line(m, {str(d): [g2]})))) and v["k"] == j["k"] and (v["post"] > v["pre"]) == f["up"] and v["z"] > 3]
            f["together"] = len(others)
            out.append(f)
    if whole:
        same = [f for f in out if abs(f["k"] - whole["k"]) <= 1 and f["up"] == whole["up"]]
        alone = max(same, key=lambda f: abs(f["size"]), default=None)
        if alone and additive and abs(alone["size"]) >= .6 * abs(whole["size"]):
            alone["score"] += .06          # the jump of the whole is the jump of this one group
        else:
            whole["score"] += .08
            out = [f for f in out if f not in same or f["score"] > whole["score"] + .1] + [whole]
    out.sort(key=lambda f: -f["score"])
    kept: list[dict] = []
    for f in out:          # the same event seen through another column is no second story
        if not any(abs(f["k"] - g["k"]) <= 1 and f["up"] == g["up"] and f["dim"] != g["dim"] for g in kept) and len(kept) < 3:
            kept.append(f)
    return kept


def _crossed(q: Cube, m: int, line: list, found: list[dict]) -> list[dict]:
    """Bulky waste of one district in one month: only seen where two columns meet."""
    if len(q.dims) < 2 or q.measures[m]["agg"] == "mean" or q.n < 8:
        return []
    level, out = sum(abs(v) for v in line if v is not None) / q.n, []
    A, B = range(len(q.dims[0]["groups"])), range(len(q.dims[1]["groups"]))
    if len(A) * len(B) > 160 or not level:
        return []
    for g in A:
        for h in B:
            y = q.line(m, {"0": [g], "1": [h]})
            j = jump(y)
            if j and not j["stays"] and j["z"] > 8 and abs(j["post"] - j["pre"]) > max(abs(j["pre"]), .03 * level):
                out.append({"kind": "spike", "score": .6 + min(.25, abs(j["post"] - j["pre"]) / level * 1.5), "m": m, "dim": 0, "g": g, "dim2": 1, "g2": h, "k": j["k"], "up": j["post"] > j["pre"], "z": j["z"], "pre": j["pre"], "post": j["post"], "size": j["post"] - j["pre"]})
    best = max(out, key=lambda f: abs(f["size"]), default=None)
    if not best or any(f["kind"] == "spike" and f["k"] == best["k"] and f["m"] == m and f["score"] > .8 for f in found):
        return []
    return [best]


def _compare(q: Cube, m: int, d: int, A: list, B: list, additive: bool) -> list[dict]:
    groups, out = q.dims[d]["groups"], []
    if len(groups) < 2:
        return []
    a = [q.value(val(m, A, {str(d): [g]})) or 0 for g in range(len(groups))]
    b = [q.value(val(m, B, {str(d): [g]})) or 0 for g in range(len(groups))]
    delta = [y - x for x, y in zip(a, b)]
    whole = sum(b) - sum(a) if additive else (q.value(val(m, B)) or 0) - (q.value(val(m, A)) or 0)
    base = abs(sum(a)) if additive else abs(q.value(val(m, A)) or 0)
    if not base:
        return []
    named = [g for g in range(len(groups)) if groups[g] != "—"]
    if additive and abs(whole) / base >= .03:
        same = [g for g in named if delta[g] * whole > 0]
        top = max(same, key=lambda g: abs(delta[g]), default=None)
        if top is not None and not OTHER.search(groups[top]):
            part = delta[top] / whole
            fair = 1 / len(groups)
            if part >= max(.4, 1.7 * fair):
                out.append({"kind": "driver", "score": .5 + min(.32, (part - fair) * .4) + min(.08, abs(whole) / base * .4) + min(.05, part * .01), "m": m, "dim": d, "g": top, "A": A, "B": B, "part": part, "up": whole > 0})
    # against the rest
    changes = [(_pct(b[g], a[g]) if q.measures[m]["unit"] not in ("%", "％") else delta[g]) or 0 for g in range(len(groups))]
    against = [g for g in named if delta[g] * whole < 0 and abs(changes[g]) >= (6 if q.measures[m]["unit"] not in ("%", "％") else 1) and not OTHER.search(groups[g]) and (not additive or b[g] + a[g] > .02 * (sum(a) + sum(b)))]
    if against and len(groups) >= 3 and len(against) <= max(1, len(groups) * .34):
        g = max(against, key=lambda g: abs(delta[g]))
        out.append({"kind": "opposite", "score": .44 + min(.3, abs(changes[g]) / 100 * .8) + min(.1, abs(delta[g]) / base * 2) - .08 * (len(against) - 1), "m": m, "dim": d, "g": g, "A": A, "B": B, "up": delta[g] > 0, "alone": len(against) == 1})
    if additive and min(sum(a), sum(b)) > 0 and min(a + b) >= 0:
        shares = [b[g] / sum(b) * 100 - a[g] / sum(a) * 100 for g in range(len(groups))]
        g = max(named, key=lambda g: abs(shares[g]) if not OTHER.search(groups[g]) else 0)
        if abs(shares[g]) >= 4:
            out.append({"kind": "share", "score": .4 + min(.38, abs(shares[g]) / 40), "m": m, "dim": d, "g": g, "A": A, "B": B, "up": shares[g] > 0, "points": shares[g]})
    return out


def _overtakes(q: Cube, m: int, d: int) -> list[dict]:
    groups, out = q.dims[d]["groups"], []
    top = [g for g in range(min(8, len(groups))) if groups[g] != "—" and not OTHER.search(groups[g])]
    raw = {g: q.line(m, {str(d): [g]}) for g in top}
    lines = {g: smooth(q, y) for g, y in raw.items()}
    level = sum(abs(v) for g in top for v in lines[g] if v is not None) / max(1, sum(v is not None for g in top for v in lines[g]))
    need = 2 if q.n < 12 else 3
    for a in top:
        for b in top:
            both = [None not in (x, y) for x, y in zip(lines[a], lines[b])]
            if a == b or sum(both) < .85 * q.n:
                continue
            gap = [x - y if ok else 0 for x, y, ok in zip(lines[a], lines[b], both)]          # a year that nobody counted decides nothing
            real = [x - y if ok else 0 for x, y, ok in zip(raw[a], raw[b], both)]
            best = None
            for k in range(need if q.n > 4 else 1, q.n - need + 1 if q.n > 4 else q.n):
                before, after = gap[:k], gap[k:]
                fit = sum(x < 0 for x in before) / len(before) + sum(x > 0 for x in after) / len(after)
                if fit >= 1.72 and gap[k] > 0 and real[k] > 0 and min(gap[k - 1], real[k - 1]) <= 0 and (best is None or fit > best[1]):
                    best = (k, fit)
            if best is None:
                continue
            k, w = best[0], max(1, min(q.cycle or 3, best[0], q.n - best[0]))
            lead, lag = sum(gap[-w:]) / w / level, -sum(gap[:w]) / w / level
            strength = min(lead, lag)
            if strength < .04:
                continue
            place = sum(sum(lines[g][-w:]) > sum(lines[a][-w:]) for g in top)          # 0: it is the first now
            out.append({"kind": "overtake", "score": .46 + min(.22, strength * .5) + (.12 if place == 0 else .04 if place == 1 else 0), "m": m, "dim": d, "g": a, "h": b, "k": k, "first": place == 0})
    return sorted(out, key=lambda f: -f["score"])[:1]


def _season(q: Cube, m: int, line: list) -> list[dict]:
    c = q.cycle
    f = season(q, line)
    if not f or c < 4:
        return []
    years = q.n // c
    y = [line[i] / max(1e-9, sum(line[(i // c) * c:(i // c) * c + c]) / c) for i in range(years * c)]
    high = max(range(c), key=lambda i: f[i])
    low = min(range(c), key=lambda i: f[i])
    hits = sum(max(range(c), key=lambda i: y[k * c + i]) in ((high - 1) % c, high, (high + 1) % c) for k in range(years))
    # two years agree with each other: the pattern is real, not noise
    first, second = y[:c], y[c:2 * c]
    r = (correlation(list(zip(first, second))) if c > 4 else correlation(list(zip(y, y[c:])))) or 0          # four quarters are too few to compare: all the years together
    swing = f[high] - f[low]
    if swing < .18 or r < .55 or hits < max(2, .6 * years):
        return []
    return [{"kind": "season", "score": .42 + min(.36, swing * .42) + min(.06, (r - .55) * .15), "m": m, "high": high, "low": low, "years": years}]


def _apart(q: Cube, m: int, A: list, B: list) -> list[dict]:
    out = []
    for o in range(len(q.measures)):
        if o == m or q.measures[o]["count"] and any(not x["count"] for i, x in enumerate(q.measures) if i not in (m, o)) and q.measures[m]["count"]:
            continue
        x, y = [(_pct(q.value(val(k, B)), q.value(val(k, A)))) for k in (m, o)]
        if x is None or y is None or x * y >= 0 or min(abs(x), abs(y)) < 3:
            continue
        out.append({"kind": "apart", "score": .58 + min(.3, abs(x - y) / 80), "m": m, "o": o, "A": A, "B": B, "up": x > 0})
    return sorted(out, key=lambda f: -f["score"])[:1]


def _ranking(q: Cube, m: int, d: int, now, additive: bool) -> list[dict]:
    groups = q.dims[d]["groups"]
    values = [(v, g) for g in range(len(groups)) if groups[g] != "—" and (v := q.value(val(m, now, {str(d): [g]}))) is not None]
    if len(values) < 3 or min(v for v, _ in values) < 0:
        return []
    values.sort(reverse=True)
    if OTHER.search(groups[values[0][1]]) and additive:
        return []
    total, k = sum(v for v, _ in values), len(values)
    top, rest = values[0][0], values[1][0]
    share = top / total if total else 0
    n3 = 3 if k >= 8 else 2 if k >= 5 else 1
    few = sum(v for v, _ in values[:n3]) / total if total else 0
    alone = top / rest if rest else 9
    score = .3 + min(.3, max(0, share - 1.6 / k) * .7) + min(.12, max(0, alone - 1.25) * .2) if additive else .34 + min(.2, (top - values[-1][0]) / max(1e-9, abs(top)) * .3)
    return [{"kind": "rank", "score": score + (.3 if q.n < 3 else 0), "m": m, "dim": d, "order": [g for _v, g in values], "t": now, "few": n3, "fewshare": few}]


def _words(name: str) -> set[str]:
    """What two names have in common: whole words in English, pairs of letters in Japanese and Chinese"""
    if name.isascii():
        return {w.rstrip("s") for w in re.findall(r"[a-z]{4,}", name.lower())} - {"average", "total", "number", "rate", "time", "minute", "hour", "percentage"}
    return {a + b for a, b in zip(name, name[1:])} - {"年間", "平均", "合計"}


def _relation(q: Cube, m: int, now) -> list[dict]:
    out = []
    for d in range(len(q.dims)):
        k = len(q.dims[d]["groups"])
        if k < 8:
            continue
        for o in range(len(q.measures)):
            if o == m or q.measures[o]["count"]:
                continue
            x = {"op": "r", "m": m, "m2": o, "dim": d, **({"t": list(now)} if now else {})}
            if _words(q.measures[m]["name"]) & _words(q.measures[o]["name"]):
                continue          # leftovers and the rate of leftovers: of course they go together
            r = q.value(x)
            if r is not None and abs(r) >= max(.7, 2.8 / math.sqrt(k)):
                out.append({"kind": "relation", "score": (.62 if q.n < 3 else .3) + (abs(r) - .7) * .7, "m": m, "o": o, "dim": d, "t": now, "r": r})
    return sorted(out, key=lambda f: -f["score"])[:1]


ORDER = ["overall", "peak", "valley", "season", "break", "spike", "driver", "opposite", "share", "overtake", "apart", "rank", "relation"]


def choose(found: list[dict], most: int = 6, least: float = .5) -> list[dict]:
    """The chapters: the best of every kind first, no subject told twice in the same way, then in an order that reads well."""
    kept: list[dict] = []
    for f in found:
        same = [k for k in kept if k["kind"] == f["kind"]]
        if len(kept) >= most or f["score"] < least and len(kept) >= 2 or len(same) >= (2 if f["kind"] in ("break", "spike", "rank") else 1):
            continue
        if f["kind"] == "rank" and same and (same[0]["dim"], same[0]["m"]) == (f["dim"], f["m"]):
            continue
        if f["kind"] in ("driver", "opposite", "share") and any(k["kind"] in ("driver", "opposite", "share") and (k["dim"], k["g"]) == (f["dim"], f["g"]) for k in kept):
            continue
        kept.append(f)
    return sorted(kept, key=lambda f: (ORDER.index(f["kind"]), -f["score"]))
