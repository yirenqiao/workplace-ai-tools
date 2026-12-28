"""What the columns mean, and every calculation of an article.

A number is never stored alone. It is stored as an expression over the cells ({"op": "pct", "a": …, "b": …}); this file works it out,
and article/story.js works it out again in the browser of the reader, from the rows that travel with the article.

val    sum (or mean, by the kind of the measure) over the periods t = [first, last] and the groups d = {"dimension": [index, …]}
per    the same, divided by the number of periods       pct, diff, times, share   of two other expressions a and b
rank   place among the groups of a dimension            streak   how many periods in a row it rose (or fell) up to the last one
n      how many periods or groups there are             r        correlation of two measures over the groups
k      a fixed number (twelve months)
"""
from __future__ import annotations

import math
import re
from collections import Counter, defaultdict
from functools import lru_cache

from . import when
from .words import words

# the words of English column names stand beside the Japanese and Chinese ones
MEAN = re.compile(r"(?<![a-z])(?<!business )rates?(?![a-z])|ratio|average|avg|\bmean\b|median|price|temperature|humidity|score|rating|satisfaction|per ?cent|occupancy|utili[sz]ation|capacity used|(?:waiting|response|handling|delivery|journey|turnaround|queue|lunch) time|length of stay|\bspeed\b|\bmpg\b|density|on[- ]time|\bper\b|^(?:days|weeks|hours|minutes) (?:to|taken|until|waited)\b|率|割合|平均|単価|価格$|気温|温度|湿度|点数|得点|スコア|満足|密度|時給|年齢|当たり|あたり|均价|人均|比例|℃|°C", re.I)
STOCK = re.compile(r"\bmembers(?:hip)?\b|population|inventory|headcount|\bstock\b(?! (?:sold|loss|issued))|balance|enrol|on roll|tenants|subscribers|registered|residents|employees|staff in post|\bfte\b|waiting list|outstanding|arrears|caseload|open (?:cases|tickets|jobs)|vacanc|人口|在庫|会員数|世帯数|残高|従業員|職員数|在籍|登録者|生徒数|児童数|園児|部員|利用者登録|会员数|库存|员工", re.I)
MONEY = re.compile(r"sales|revenue|turnover|takings|income|amount|売上|売り上げ|金額|収入|収益|販売額|销售额|营业额|金额", re.I)
PLAN = re.compile(r"budget|target|\bplan|forecast|previous|last year|prior", re.I)          # what was meant to be, not what was
COUNTED = re.compile(r"^(?:number|no\.?|count|total|quantity|qty|units|items|crossings|sessions|orders|jobs|tickets|sales)\b", re.I)
PIECES = re.compile(r"^(?:units|qty|quantity|items|pieces|cases|boxes)(?: sold| ordered)?$", re.I)
PEOPLE = re.compile(r"visit|journeys|passenger|admission|attendance|footfall|appointment|booked|bookings|\bcalls|loans|customers|borrowers|members|patients|donors", re.I)
MAIN = re.compile(r"^(?:(?:net |total |gross )?(?:sales|revenue|turnover|spend)(?: value)?|売上(?:金額|高|額)?|金額|販売額|销售额|金额)$", re.I)
SKIP = re.compile(r"^(?:(?:unit |list )?price|lat(?:itude)?\b|lon(?:gitude)?\b|age$|floor|capacity$|単価|価格|通し|連番|年齢|緯度|経度|单价)", re.I)
OTHER = re.compile(r"^(?:(?:all )?others?\b|misc|sundry|その他|他|そのほか|其他|其它)", re.I)
PERSON = re.compile(r"\bstaff|employee|person|driver|manager|adviser|officer|handled by|entered by|担当|氏名|名前|社員|職員$|负责人|姓名", re.I)
WORDY = re.compile(r"sales|cost|profit|count|number|\bno\. of|visit|rate|total|hours|minutes|amount|takings|turnover|income|revenue|spend|expenditure|donation|members|footfall|orders|calls|attend|admission|appointment|loans|issues|passenger|journeys|trips|bookings|enquir|complaint|incident|repairs|jobs|deliver|parcels|weight|volume|kwh|electricity|\bgas\b|water|energy|usage|\buse\b|consumption|"
                   r"rainfall|temperature|emission|waste|mileage|\bmiles|score|average|price|value|margin|budget|stock|headcount|absence|sick|pupils|students|patients|tickets|meals|covers|harvest|yield|production|output|percent|arrears|satisfaction|occupancy|users|customers|records|units|litres|tonnes|数|額|率|量|高$|費|売上|原価|利益|人$|件$|円|時間|平均|日数|点|気温|人次|费|率", re.I)
TOTAL = re.compile(r"計$|合计|\btotal|^all\b|^overall|^average|^mean$|^annual$|^full year$|change|variance|difference|^ytd|%$", re.I)
MAX_GROUPS, CYCLE = 60, {"month": 12, "quarter": 4, "half": 2}


def guess(table: dict, money: str = "", hint: str = "") -> dict:
    """The first reading of the columns. The user can change all of it."""
    cols = table["columns"]
    numbers = [c for c in cols if c["kind"] == "number"]
    times = [c for c in cols if c["kind"] == "time"]
    n = len(table["rows"])

    dated = [(c, *_split(c)) for c in numbers]
    dated = [d for d in dated if d[1]]
    same = len(dated) >= 2 and len({p for _c, p, _r in dated}) == 1 and all(r for _c, _p, r in dated)          # "Budget 2025/26 | Actual 2025/26": the year says nothing
    months = next((c for c in numbers if re.fullmatch(r"月|month|月份", c["name"], re.I)), None)
    if months:          # Year | Month | …
        years = next((c for c in times if when.grain_of(_first(table, c)) in ("year", "fiscal")), None)
        if years:
            times = [years, months]
            numbers.remove(months)
    elif len(times) >= 2:
        a = next((c for c in times if when.grain_of(_first(table, c)) in ("year", "fiscal")), None)
        b = next((c for c in times if when.grain_of(_first(table, c)) in ("name", "quartername")), None)
        times = [a, b] if a and b else [max(times, key=lambda c: (-when.GRAINS[when.grain_of(_first(table, c))], len({r[cols.index(c)] for _r, r in table["rows"]})))]
    config = {"layout": "long", "time": [c["col"] for c in times], "dims": [], "measures": [], "main": 0, "off": []}
    values = {c["col"]: [r[i] for _r, r in table["rows"]] for i, c in enumerate(cols)}
    texts = [c for c in cols if c["kind"] == "text"]
    if len({p for _c, p, _r in dated}) >= 2 and (not times or len(times) == 1 and when.grain_of(_first(table, times[0])) in ("name", "quartername") and all(when.grain_of(p) in ("year", "fiscal") for _c, p, _r in dated)          # months down the side, years across the top
                                                            or len(times) == 1 and when.grain_of(_first(table, times[0])) in ("year", "fiscal") and sum(when.grain_of(p) in ("name", "quartername") and not r for _c, p, r in dated) >= 3):          # or the other way round
        config["layout"] = "periods"
        if times:
            dated = [d for d in dated if (when.grain_of(d[1]) in ("name", "quartername")) == (when.grain_of(_first(table, times[0])) in ("year", "fiscal"))]
        numbers = [c for c, _p, _rest in dated]
    limit = MAX_GROUPS if times else 200
    for c in texts:
        kinds = Counter(v for v in values[c["col"]] if v is not None)
        if 2 <= len(kinds) <= limit and (not times or len(kinds) <= max(2, n / 2)):
            config["dims"].append(c["col"])
    if config["layout"] == "long" and times and not config["dims"] and len(numbers) >= 3 and (_adds_up(table, numbers) or sum(bool(WORDY.search(c["name"])) for c in numbers) < len(numbers) / 2 and len({c["unit"] for c in numbers if not TOTAL.search(c["name"])}) == 1):
        config["layout"] = "groups"          # Month | Ashcombe | Dunmere | Wexcliffe
    config["dims"] = sorted(config["dims"], key=lambda c: (bool(PERSON.search(_name(cols, c))), len(set(values[c])) > 12))[:3]
    if config["layout"] == "long":
        order = [c for c in numbers if not SKIP.search(c["name"])] or numbers
        about = when.norm(f"{table['title']} {hint}").replace("_", " ")
        order = sorted(order, key=lambda c: (bool(PLAN.search(c["name"])), not MAIN.search(c["name"]), -_shared(c["name"], about, order), {"sum": 0, "last": 0 if times else 1, "mean": 2}[_agg(c["name"], c["unit"])], bool(PIECES.search(c["name"])), not (MONEY.search(c["name"]) or PEOPLE.search(c["name"]) or c["unit"][:1] == "£")))
        config["measures"] = [{"col": c["col"], "name": c["name"], "unit": c["unit"] or table["unit"] if not c["unit"] and _agg(c["name"], "") != "mean" else c["unit"], "agg": _agg(c["name"], c["unit"])} for c in order[:6]]
        if len(table["rows"]) > 60:          # many single events: their minutes are added up, not averaged
            for m in config["measures"]:
                if m["agg"] == "mean" and m["unit"] in ("分", "秒", "minutes", "seconds") and not MEAN.search(m["name"]):
                    m["agg"] = "sum"
        if len(table["rows"]) > 60 and (times or not numbers) and not any(re.search(r"件数|records|笔数", c["name"], re.I) for c in numbers):          # many rows per period: how many there are is a measure too
            one = next((m[1] for c in texts if (m := re.match(r"(\w[\w ]*?) (?:no\.?|number|ref|reference|id)$", c["name"], re.I))), "")          # "Order no": the rows are orders
            if not one and (m := re.match(r"(?!daily|weekly|monthly|data|sheet|table|event)([a-z]+?)s? (?:log|list|register|book|records?|export|report)$", table.get("sheet", ""), re.I)):          # so are those of a "Run log"
                one = m[1]
            config["measures"].append({"col": -1, "name": words("en").plural(one).capitalize() if one else "", "unit": "", "agg": "sum"})
        if len(config["measures"]) > 1 and config["measures"][-1]["col"] == -1:          # a log with nothing but its miles: how often comes before how far
            top = next(c for c in numbers if c["col"] == config["measures"][0]["col"])
            if not (top["unit"][:1] in "£$€" and top["unit"] or any(p.search(top["name"]) for p in (MONEY, PEOPLE, MAIN, COUNTED)) or _agg(top["name"], top["unit"]) != "sum") and top["name"].isascii() and config["measures"][-1]["name"]:
                config["main"] = len(config["measures"]) - 1
        if same:
            for m in config["measures"]:
                m["name"] = next((r for c, _p, r in dated if c["col"] == m["col"]), m["name"])
    else:
        rest = list(dict.fromkeys(r for _c, _p, r in dated if not TOTAL.search(r))) if config["layout"] == "periods" else [""]
        if by := re.search(r"\bby (?!month|week|year|quarter|day|financial)([a-z][a-z -]{2,24}?)(?:,| and | \(|$| per |:| [–-] | \d| for | in )", table["title"], re.I):
            config["group"] = by[1]
        for r in rest[:6]:
            name = r or _title_measure(table)
            unit = next((c["unit"] for c, _p, x in dated if x == r and c["unit"]), "") if config["layout"] == "periods" else numbers[0]["unit"]
            config["measures"].append({"col": -2, "part": r, "name": name, "unit": unit or table["unit"], "agg": _agg(name, unit or table["unit"])})
    for m in config["measures"]:
        if not m["unit"] and m["agg"] == "sum" and not m["name"].isascii() and MONEY.search(m["name"]) and not re.search(r"数|件", m["name"]):
            m["unit"] = money          # 「金額」 without a unit is in the money of the country; shown on the page of the data, can be changed. English names: no guess, "Sales" may be pieces
    return config


def _shared(name: str, title: str, columns: list[dict]) -> int:
    """Does the title speak of this column? A word that several columns share is the topic."""
    name = when.norm(name)
    pairs = {name[i:i + 2] for i in range(len(name) - 1) if re.fullmatch(r"[\u3400-\u9fff\u30a1-\u30fa]{2}", name[i:i + 2]) and name[i:i + 2] in title}
    return max([sum(p in when.norm(c["name"]) for c in columns) for p in pairs], default=int(len(name) > 3 and name.lower() in title.lower()))


def _name(cols: list[dict], col: int) -> str:
    return next(c["name"] for c in cols if c["col"] == col)


def _first(table: dict, c: dict) -> str:
    i = table["columns"].index(c)
    return next(r[i] for _r, r in table["rows"] if r[i] is not None)


def _adds_up(table: dict, numbers: list[dict]) -> bool:
    """One column is the total of the others: they are parts of one thing."""
    cols = [table["columns"].index(c) for c in numbers]
    whole = next((i for c, i in zip(numbers, cols) if re.search(r"^(?:grand |overall )?total|計$|合计", c["name"], re.I)), None)
    parts = [i for c, i in zip(numbers, cols) if i != whole and not TOTAL.search(c["name"])]
    rows = [r for _r, r in table["rows"] if whole is not None and r[whole] is not None]
    return len(parts) >= 2 and bool(rows) and sum(abs(r[whole] - sum(r[i] or 0 for i in parts)) <= max(1, abs(r[whole]) * .002) for r in rows) >= .8 * len(rows)


def _split(c: dict) -> tuple[str | None, str]:
    """A column "2025/26 Sales" -> (FY2025, Sales)"""
    name = c["name"]
    if c.get("when"):
        return c["when"], ""
    whole = when.period(name)
    if whole:
        return whole, ""
    found = when.mentions(name)
    if len(found) == 1:
        a, b, key = found[0]
        rest = re.sub(r"\s+", " ", name[:a] + name[b:]).strip(" 　_-・の,()")
        return key, rest
    return None, name


def _title_measure(table: dict) -> str:
    """The only name a cross table has for its numbers is its title."""
    t = re.sub(r"\s*[(（][^)）]*(?:[)）]|$)", "", table["title"])
    for _a, _b in ((a, b) for a, b, _k in reversed(when.mentions(t))):
        t = t[:_a] + "\0" + t[_b:]
    if t.isascii() or not re.search(r"[\u3040-\u9fff]", t):          # "Brackenmoor Trading Ltd: Monthly sales by branch, 2023/24 to 2025/26" -> Sales
        parts = [x.strip(" \0") for x in re.split(r"[:|–—;\0]|\s-\s|,", t) if len(x.strip(" \0")) > 2]
        part = next((x for x in parts if re.search(r"\s(?:by|per)\s", x)), None) or next((x for x in parts if WORDY.search(x)), parts[0] if parts else "")
        part = re.split(r"\s+(?:by|per)\b" if re.search(r"\s(?:by|per)\s", part) else r"\s+(?:for|in|at|from|to|and|over|across|since|during|between)\b", part)[0]
        part = re.split(r"\s+(?:for|in|at|from|over|across|since|during|between)\b", part)[0].strip(" /&")
        while (short := re.sub(r"^(?:the|our|monthly|weekly|daily|annual|yearly|quarterly|total|number of|(?:summary|table|overview|breakdown|analysis|list) of|report on)\s+|\s+(?:report|summary|analysis|figures|data|statistics|table|return|log)$", "", part, flags=re.I)) != part:
            part = short
        return part[:1].upper() + part[1:40]
    t = t.replace("\0", "")
    t = re.sub(r"^.*(?:別の|別|ごとの)\s*", "", t)
    t = re.sub(r"(?:の)?(?:推移|一覧表?|集計表?|実績|状況|統計|月次|年次|年度|推计|按月|按年|(?<=.)表$|まとめ|について)+", " ", t)
    t = re.sub(r"^各(?:门店|分店|店舗|店|地区|区|校|部门|部門|路线|路線|科)(?:的|の)?", "", t.strip())
    t = re.sub(r"^.*[\u3400-\u9fff\u30a0-\u30ff](?:の|的)(?=\S{2})", "", t.strip())          # 公共施設の電気使用量 -> 電気使用量
    words = [w for w in re.split(r"[\s　・/\-~〜–—:：【】「」]+", t) if len(w) >= 2]
    return next((w for w in words if WORDY.search(w)), words[-1] if words else "")[:30]


def _agg(name: str, unit: str) -> str:
    if unit in ("%", "％", "℃", "°C", "点", "points", "mph") or unit in ("分", "秒", "minutes", "seconds") and not re.search(r"延べ|total", name, re.I) or MEAN.search(name):
        return "mean"
    return "last" if STOCK.search(name) else "sum"


class Cube:
    """The table as periods x groups. Every value keeps the cells that it was made of."""

    def __init__(self, table: dict, config: dict, count_name: str = "records", count_unit: str = "", group_name: str = "group", value_name: str = "value"):
        self.table, self.config, self.notes = table, config, []
        cols = {c["col"]: i for i, c in enumerate(table["columns"])}
        found: list[list[tuple]] = []          # per measure: (row, col, period, groups, value)
        self.measures, self.dims = [], []
        layout, dims = config["layout"], [d for d in config["dims"] if d in cols]
        self.names = [_name(table["columns"], d) for d in dims]
        self.names = [(config.get("group") or group_name) if re.fullmatch(r"[A-Z]{1,2}", n) else n for n in self.names]          # a column without a heading
        time = [cols[c] for c in config["time"] if c in cols]

        def at(line: list) -> str | None:
            if not time:
                return None
            if len(time) == 2:
                y, m = line[time[0]], line[time[1]]
                return when.within(y, m) if y and m else None
            return line[time[0]]
        if layout == "long":
            for m in config["measures"]:
                c, cells = m["col"], []
                for r, line in table["rows"]:
                    v = 1 if c == -1 else line[cols[c]]
                    if v is not None and (not time or at(line)):
                        cells.append((r, c if c >= 0 else (config["time"] or [0])[0], at(line), tuple(line[cols[d]] or "—" for d in dims), v))
                self.measures.append({"name": m["name"] or count_name, "unit": m["unit"] or ("" if m["name"] else count_unit), "agg": m["agg"], "count": c == -1})
                found.append(cells)
        else:
            groups = layout == "groups"
            for m in config["measures"]:
                cells = []
                for c in table["columns"]:
                    if c["kind"] != "number" or groups and TOTAL.search(c["name"]):
                        continue
                    key, rest = (None, c["name"]) if groups else _split(c)
                    if not groups and (key is None or rest != m.get("part", "")):
                        continue
                    i = cols[c["col"]]
                    for r, line in table["rows"]:
                        if line[i] is not None and (t := _when(key, at(line) if time else None)):
                            cells.append((r, c["col"], t, (c["name"],) if groups else tuple(line[cols[d]] or "—" for d in dims), line[i]))
                self.measures.append({"name": m["name"] or value_name, "unit": m["unit"], "agg": m["agg"], "count": False})
                found.append(cells)
            if groups:
                self.names = [config.get("group") or group_name]
        self.main = min(config.get("main", 0), len(self.measures) - 1)
        self._times(found)
        self._groups(found)
        self._add_up(found)

    # -- building ----------------------------------------------------------------------------------------------------
    def _times(self, found: list) -> None:
        keys = Counter(c[2] for cells in found for c in cells if c[2])
        self.times: list[str] = []
        self.grain = ""
        if not keys:
            return
        grain = Counter(when.grain_of(k) for k in keys).most_common(1)[0][0]
        for cells in found:          # one total line of another kind ("2025/26" among months) must not mix in
            cells[:] = [c for c in cells if c[2] and when.grain_of(c[2]) == grain]
        keys = [k for k in dict.fromkeys(c[2] for cells in found for c in cells)]
        days = sorted(keys) if grain == "day" else []
        if grain == "day" and (when.start(days[-1]) - when.start(days[0])).days > 100:
            grain, last = "month", defaultdict(str)
            for d in days:
                last[d[:7]] = max(last[d[:7]], d)
            ends = sorted(int(v[8:]) for v in last.values())
            months = sorted(last)
            if len(months) > 3 and int(last[months[-1]][8:]) < ends[len(ends) // 4] - 3:
                self.notes.append({"code": "partial", "period": months[-1], "until": last[months[-1]]})
                for cells in found:
                    cells[:] = [c for c in cells if c[2][:7] != months[-1]]
            first = min(days)
            if len(months) > 4 and int(first[8:]) > 8:
                self.notes.append({"code": "partial_first", "period": months[0], "until": first})
                for cells in found:
                    cells[:] = [c for c in cells if c[2][:7] != months[0]]
            for m, cells in zip(self.measures, found):
                if m["agg"] == "last":          # a stock: only the last day of the month counts
                    top: dict = {}
                    for c in cells:
                        top[c[2][:7], c[3]] = max(top.get((c[2][:7], c[3]), ""), c[2])
                    cells[:] = [c for c in cells if top[c[2][:7], c[3]] == c[2]]
                cells[:] = [(r, col, t[:7], d, v) for r, col, t, d, v in cells]
            keys = list(dict.fromkeys(c[2] for cells in found for c in cells))
        self.grain = grain
        if grain in ("name", "quartername", "step"):
            self.times = keys          # in the order of the file: April comes first in a financial year
        else:
            keys.sort()
            self.times, every = [keys[0]], set(keys)
            while self.times[-1] != keys[-1] and len(self.times) < 2000:          # a missing month is a gap, not the next month
                nxt = when.end(self.times[-1])
                key = {"day": nxt.isoformat(), "week": f"W{nxt.isoformat()}", "month": nxt.isoformat()[:7], "year": str(nxt.year), "fiscal": f"FY{nxt.year}"}.get(grain) or _next(self.times[-1])
                if grain not in ("day", "week") or key in every:
                    self.times.append(key)
                else:
                    self.times.append(next(k for k in keys if k > self.times[-1]))
        if len(self.times) > 3:          # the last period of a table that is not filled in yet
            main = Counter(c[2] for c in found[self.main])
            if main and grain != "day" and main[self.times[-1]] < .5 * sorted(main.values())[len(main) // 2] and self.measures[self.main]["agg"] != "sum" or main and main[self.times[-1]] == 0:
                gone = self.times.pop()
                self.notes.append({"code": "thin", "period": gone, "until": ""})
                for cells in found:
                    cells[:] = [c for c in cells if c[2] != gone]

    def _groups(self, found: list) -> None:
        for d in range(len(self.names)):
            while True:          # a group that is the sum of all others is a total in disguise
                tot: dict = defaultdict(float)
                per: dict = defaultdict(lambda: defaultdict(float))
                for _r, _c, t, g, v in found[self.main]:
                    tot[t] += v
                    per[g[d]][t] += v
                whole = next((g for g, x in per.items() if len(per) > 2 and self.measures[self.main]["agg"] != "mean" and len(x) >= .9 * len(tot) and sum(abs(tot[t] - 2 * v) <= max(.51, abs(v) * .002) for t, v in x.items()) >= .9 * len(x)), None)
                if whole is None or len(found[self.main]) < 6:
                    break
                self.notes.append({"code": "whole", "group": whole})
                for cells in found:
                    cells[:] = [c for c in cells if c[3][d] != whole]
            size: Counter = Counter()
            for _r, _c, _t, g, v in found[self.main]:
                size[g[d]] += abs(v)
            for cells in found:
                for c in cells:
                    size.setdefault(c[3][d], 0)
            order = list(dict.fromkeys(c[3][d] for cells in found for c in cells))
            self.dims.append({"name": self.names[d], "groups": sorted(order, key=lambda g: (g == "—", bool(OTHER.search(g)), -size[g]))})

    def _add_up(self, found: list) -> None:
        self.cells, self.sums, self.where = [], [], []
        t_at = {k: i for i, k in enumerate(self.times)}
        g_at = [{g: i for i, g in enumerate(d["groups"])} for d in self.dims]
        for cells in found:
            out, sums, where = [], {}, defaultdict(list)
            for r, c, t, g, v in cells:
                key = (t_at.get(t, -1), *(g_at[i][x] for i, x in enumerate(g)))
                if key not in sums:
                    sums[key] = [0, 0]
                sums[key][0] += v
                sums[key][1] += 1
                where[key].append(len(out))
                out.append((r, c, *key, v))
            self.cells.append(out)
            self.sums.append(sums)
            self.where.append(where)
        main = self.sums[self.main]
        self.rowwise = bool(main) and sum(n for _s, n in main.values()) / len(main) > 2          # single events: none in a month means zero
        self._val = lru_cache(200_000)(self._value)
        self.n = len(self.times)
        self.cycle = CYCLE.get(self.grain, 0)

    # -- calculating ---------------------------------------------------------------------------------------------------
    def _value(self, m: int, t: tuple | None, d: tuple) -> float | None:
        agg = self.measures[m]["agg"]
        if t and agg == "last":
            t = (t[1], t[1])
        total, count = 0, 0
        want = dict(d)
        for key, (s, n) in self.sums[m].items():
            if t and not t[0] <= key[0] <= t[1] or any(key[1 + i] not in g for i, g in want.items()):
                continue
            total += s
            count += n
        if not count:
            return 0 if self.rowwise and agg == "sum" else None
        return total / count if agg == "mean" else total

    def value(self, x: dict) -> float | None:
        op = x["op"]
        if op in ("val", "per"):
            t = tuple(x["t"]) if x.get("t") else None
            if x.get("ts"):          # periods that do not follow each other: every August
                each = [v for i in x["ts"] if (v := self.value({**x, "op": "val", "t": [i, i], "ts": None})) is not None]
                return sum(each) / (len(each) if op == "per" or self.measures[x["m"]]["agg"] != "sum" else 1) if each else None
            v = self._val(x["m"], t, tuple(sorted((int(k), tuple(g)) for k, g in x.get("d", {}).items())))
            return v / (t[1] - t[0] + 1) if op == "per" and v is not None and t and self.measures[x["m"]]["agg"] == "sum" else v
        if op in ("pct", "diff", "times", "share"):
            a, b = self.value(x["a"]), self.value(x["b"])
            if a is None or b is None or op != "diff" and not b:
                return None
            return {"diff": lambda: a - b, "pct": lambda: (a - b) / abs(b) * 100, "times": lambda: a / b, "share": lambda: a / b * 100}[op]()
        if op == "rank":
            dim, (mine, *_), vals = x["dim"], x["d"][str(x["dim"])], []
            for g in range(len(self.dims[dim]["groups"])):
                v = self.value({"op": "val", "m": x["m"], "t": x.get("t"), "d": {**x["d"], str(dim): [g]}})
                vals.append(v if v is not None else -math.inf)
            return 1 + sum(v < vals[mine] and v > -math.inf if x.get("low") else v > vals[mine] for v in vals)
        if op == "streak":
            n, t = 0, x["t"][1]
            while t - 1 >= x["t"][0]:
                a, b = (self.value({"op": "val", "m": x["m"], "t": [i, i], "d": x.get("d", {})}) for i in (t, t - 1))
                if a is None or b is None or (a - b) * (-1 if x.get("low") else 1) <= 0:
                    break
                n, t = n + 1, t - 1
            return n
        if op == "k":          # twelve months in a year
            return x["v"]
        if op == "n":
            return len(self.dims[x["dim"]]["groups"]) if x["of"] == "groups" else x["t"][1] - x["t"][0] + 1
        if op == "r":
            pairs = [(a, b) for g in range(len(self.dims[x["dim"]]["groups"])) if (a := self.value({"op": "val", "m": x["m"], "t": x.get("t"), "d": {str(x["dim"]): [g]}})) is not None and (b := self.value({"op": "val", "m": x["m2"], "t": x.get("t"), "d": {str(x["dim"]): [g]}})) is not None]
            return correlation(pairs)
        raise ValueError(op)

    def line(self, m: int, d: dict | None = None) -> list:
        return [self.value({"op": "val", "m": m, "t": [i, i], "d": d or {}}) for i in range(self.n)]

    def cells_of(self, x: dict) -> list[int]:
        """Which cells of measure x["m"] a val or per was made of."""
        if x.get("ts"):
            return sorted(c for i in x["ts"] for c in self.cells_of({**x, "t": [i, i], "ts": None}))
        t, want = x.get("t"), {int(k): set(g) for k, g in x.get("d", {}).items()}
        if t and self.measures[x["m"]]["agg"] == "last":
            t = [t[1], t[1]]
        return sorted(i for key, idx in self.where[x["m"]].items() if (not t or t[0] <= key[0] <= t[1]) and all(key[1 + k] in g for k, g in want.items()) for i in idx)


def _when(key: str | None, side: str | None) -> str | None:
    """The period of a cell from its heading and its row: 2025/26 over April, or April over 2025"""
    if key and side:
        return when.within(side, key) if key[0] in "MN" else when.within(key, side)
    return key or side


def _next(key: str) -> str:
    head, n = key[:-1], int(key[-1])
    top = 4 if "-Q" in key else 2
    if n < top:
        return f"{head}{n + 1}"
    fy, y = ("FY", key[2:6]) if key.startswith("FY") else ("", key[:4])
    return f"{fy}{int(y) + 1}{head[len(fy) + 4:]}1"


def correlation(pairs: list) -> float | None:
    if len(pairs) < 5:
        return None
    n = len(pairs)
    mx, my = sum(a for a, _ in pairs) / n, sum(b for _, b in pairs) / n
    sxy = sum((a - mx) * (b - my) for a, b in pairs)
    sx, sy = math.sqrt(sum((a - mx) ** 2 for a, _ in pairs)), math.sqrt(sum((b - my) ** 2 for _, b in pairs))
    return sxy / (sx * sy) if sx and sy else None


def leaves(x: dict) -> list[dict]:
    """The val and per in an expression."""
    if x["op"] in ("val", "per"):
        return [x]
    return [leaf for k in ("a", "b") if k in x for leaf in leaves(x[k])]
