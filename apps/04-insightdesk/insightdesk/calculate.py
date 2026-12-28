"""Plan -> SQL -> result, and the same calculation a second time in plain Python on the raw rows.

SQLite and Python share no code here: conditions, groups and sums are written twice. When both agree, a mistake in
the SQL would have to exist in the same way in the Python code. The screen shows whether they agree.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from fractions import Fraction

from ai_core import periods
from ai_core.errors import AIError

from .reading import date_column
from .tables import Tables, literal, q

MAX_GROUPS, RECHECK_ROWS = 2000, 400_000


_SIGNS = {"gt": ">", "gte": ">=", "lt": "<", "lte": "<="}


def _agg(part: dict) -> str:
    if part["agg"] == "count":
        return "COUNT(*)"
    column = q(part["column"])
    return f"COUNT(DISTINCT {column})" if part["agg"] == "distinct" else f"{part['agg'].upper()}({column})"


def _metric_sql(m: dict) -> str:
    if m["kind"] == "agg":
        return _agg(m["a"])
    if m["kind"] == "ratio":
        return f"1.0 * {_agg(m['a'])} / NULLIF({_agg(m['b'])}, 0)"
    if m["kind"] == "margin":
        return f"1.0 * ({_agg(m['a'])} - {_agg(m['b'])}) / NULLIF({_agg(m['a'])}, 0)"
    return f"{_agg(m['a'])} - {_agg(m['b'])}"


def _group_sql(b: dict, fiscal: int) -> str:
    c = q(b["column"])
    return {"": c, "day": c, "month": f"substr({c}, 1, 7)", "year": f"substr({c}, 1, 4)", "week": f"date({c}, 'weekday 0', '-6 days')",
            "quarter": f"substr({c}, 1, 4) || '-Q' || ((CAST(substr({c}, 6, 2) AS INTEGER) + 2) / 3)"}[b["grain"]]


def _where(plan: dict, dates: str, period: dict | None) -> list[str]:
    out = []
    if period:
        out.append(f"{q(dates)} >= {literal(period['start'])} AND {q(dates)} < {literal(period['end'])}")
    for f in plan["filters"]:
        c, v = q(f["column"]), f["value"]
        if f["op"] == "is":
            out.append(f"{c} = {literal(v[0])}" if len(v) == 1 else f"{c} IN ({', '.join(map(literal, v))})")
        elif f["op"] == "not":
            out.append(f"({c} NOT IN ({', '.join(map(literal, v))}) OR {c} IS NULL)")
        elif f["op"] == "contains":
            out.append(f"instr({c}, {literal(v[0])}) > 0")
        else:
            out.append(f"{c} {_SIGNS[f['op']]} {literal(v[0])}")
    return out


def build_sql(plan: dict, item: dict, names: dict[str, str], period: dict | None, grouped: bool = True, fiscal: int = 4) -> str:
    metrics = {m["id"]: m for m in item["metrics"]}
    by = plan["by"] if grouped else []
    fields = [f"{_group_sql(b, fiscal)} AS {q(b['column'])}" for b in by] + [f"{_metric_sql(metrics[m])} AS {q(names[m])}" for m in plan["metrics"]]
    sql = "SELECT " + ",\n       ".join(fields) + f"\nFROM {q(item['name'])}"
    where = _where(plan, date_column(item), period)
    if where:
        sql += "\nWHERE " + "\n  AND ".join(where)
    if by:
        sql += "\nGROUP BY " + ", ".join(str(i + 1) for i in range(len(by)))
        sql += "\nORDER BY " + (", ".join(str(i + 1) for i in range(len(by))) if plan["order"] == "group" else f"{len(by) + 1} {'ASC' if plan['order'] == 'asc' else 'DESC'}, 1")
    return sql


# ---------------------------------------------------------------- the second calculation
def _group_py(value, grain: str):
    if value is None or not grain or grain == "day":
        return value
    d = date.fromisoformat(value)
    return {"month": f"{d.year:04d}-{d.month:02d}", "year": f"{d.year:04d}", "week": (d - timedelta(days=d.weekday())).isoformat(), "quarter": f"{d.year:04d}-Q{(d.month - 1) // 3 + 1}"}[grain]


def _passes(row: dict, plan: dict, dates: str, period: dict | None) -> bool:
    if period and not (row[dates] is not None and period["start"] <= row[dates] < period["end"]):
        return False
    for f in plan["filters"]:
        v = row[f["column"]]
        if f["op"] == "not":
            if v in f["value"]:
                return False
        elif v is None:
            return False
        elif f["op"] == "is":
            if v not in f["value"]:
                return False
        elif f["op"] == "contains":
            if str(f["value"][0]) not in str(v):
                return False
        elif not {"gt": v > f["value"][0], "gte": v >= f["value"][0], "lt": v < f["value"][0], "lte": v <= f["value"][0]}[f["op"]]:
            return False
    return True


def _agg_py(part: dict, rows: list[dict]):
    if part["agg"] == "count":
        return Fraction(len(rows))
    found = [r[part["column"]] for r in rows if r[part["column"]] is not None]
    if part["agg"] == "distinct":
        return Fraction(len(set(found)))
    if not found:
        return None
    exact = [Fraction(str(v)) for v in found]
    return {"sum": lambda: sum(exact), "avg": lambda: sum(exact) / len(exact), "min": lambda: min(exact), "max": lambda: max(exact)}[part["agg"]]()


def _metric_py(m: dict, rows: list[dict]):
    a = _agg_py(m["a"], rows)
    if m["kind"] == "agg":
        return a
    b = _agg_py(m["b"], rows)
    if a is None or b is None or (m["kind"] == "ratio" and b == 0) or (m["kind"] == "margin" and a == 0):
        return None
    return {"ratio": lambda: a / b, "margin": lambda: (a - b) / a, "diff": lambda: a - b}[m["kind"]]()


def recheck(plan: dict, item: dict, tables: Tables, period: dict | None, result: dict[tuple, list]) -> dict:
    """Calculates every group again from the raw rows. {"ok", "groups", "rows", "wrong": [group]}"""
    if item["rows"] > RECHECK_ROWS:
        return {"ok": None, "groups": 0, "rows": 0, "wrong": []}
    metrics = [next(m for m in item["metrics"] if m["id"] == i) for i in plan["metrics"]]
    dates = date_column(item)
    needed = {b["column"] for b in plan["by"]} | {f["column"] for f in plan["filters"]} | ({dates} if period else set())
    needed |= {p["column"] for m in metrics for p in (m["a"], m.get("b")) if p and p["column"]}
    needed = sorted(needed) or [item["columns"][0]["name"]]
    _, raw = tables.run(f"SELECT {', '.join(map(q, needed))} FROM {q(item['name'])}", RECHECK_ROWS + 1)
    groups: dict[tuple, list[dict]] = defaultdict(list)
    count = 0
    for values in raw:
        row = dict(zip(needed, values))
        if _passes(row, plan, dates, period):
            groups[tuple(_group_py(row[b["column"]], b["grain"]) for b in plan["by"])].append(row)
            count += 1
    if not plan["by"] and not groups:
        groups[()] = []
    wrong = []
    for key in set(groups) | set(result):
        again, first = [_metric_py(m, groups.get(key, [])) for m in metrics], result.get(key)
        if first is None or any((x is None) != (y is None) or (x is not None and abs(float(x) - y) > max(1e-6, abs(float(x)) * 1e-9)) for x, y in zip(again, first)):
            wrong.append(list(key))
    return {"ok": not wrong, "groups": len(groups), "rows": count, "wrong": wrong[:5]}


# ---------------------------------------------------------------- everything together
def run(plan: dict, item: dict, tables: Tables, names: dict[str, str], fiscal: int = 4) -> dict:
    """{columns, rows: [{key, values, before, change, share}], total, other, sql: [...], check, …}"""
    metrics = {m["id"]: m for m in item["metrics"]}
    width = len(plan["by"])

    def fetch(period, grouped=True) -> tuple[str, dict[tuple, list]]:
        sql = build_sql(plan, item, names, period, grouped, fiscal)
        _, rows = tables.run(sql, 50_000 if plan["top"] else MAX_GROUPS + 1)
        return sql, {tuple(r[:width if grouped else 0]): list(r[width if grouped else 0:]) for r in rows}
    sql, now = fetch(plan["period"])
    if len(now) > (49_999 if plan["top"] else MAX_GROUPS):
        raise AIError("too_many_groups", n=MAX_GROUPS)
    check = recheck(plan, item, tables, plan["period"], now)
    statements, before, total_before = [{"what": "now", "sql": sql}], {}, None
    total = fetch(plan["period"], False)[1].get((), [None] * len(plan["metrics"])) if width else now.get((), [None])
    if plan["compare"]:
        earlier = periods.shifted(plan["period"], plan["compare"])
        old_sql, old = fetch(earlier)
        again = recheck(plan, item, tables, earlier, old)
        check = {**check, "ok": None if check["ok"] is None else check["ok"] and again["ok"], "groups": check["groups"] + again["groups"], "rows": check["rows"] + again["rows"], "wrong": check["wrong"] + again["wrong"]}
        statements.append({"what": "before", "sql": old_sql})
        before = {_later(k, plan, earlier): v for k, v in old.items()}
        total_before = fetch(earlier, False)[1].get(()) if width else old.get(())
    keys = list(now) + [k for k in before if k not in now]
    if plan["order"] == "group":
        keys.sort(key=lambda k: tuple(str(x) for x in k))
    if plan["order"] in ("up", "down"):        # by how much it changed, not by how large it is
        keys.sort(key=lambda k: ((now.get(k) or [0])[0] or 0) - ((before.get(k) or [0])[0] or 0), reverse=plan["order"] == "up")
    additive = [metrics[m]["kind"] == "diff" or metrics[m]["a"]["agg"] in ("sum", "count") and metrics[m]["kind"] == "agg" for m in plan["metrics"]]
    rows = []
    for key in keys:
        values, old = now.get(key), before.get(key)
        rows.append({"key": list(key), "values": values or [0 if a else None for a in additive], "before": old if plan["compare"] else None,
                     "share": values[0] / total[0] if additive[0] and values and values[0] is not None and total[0] and width == 1 and not plan["by"][0]["grain"] and total[0] > 0 else None})
    shown, other = rows, None
    if plan["top"] and len(rows) > plan["top"]:
        shown = rows[:plan["top"]]
        if all(additive):
            rest = rows[plan["top"]:]
            other = {"count": len(rest), "values": [sum(r["values"][i] or 0 for r in rest) for i in range(len(additive))]}
    return {"rows": shown, "groups": len(rows), "other": other, "total": total, "total_before": total_before, "additive": additive, "sql": statements, "check": check,
            "last": tables.run(f"SELECT MAX({q(date_column(item))}) FROM {q(item['name'])}")[1][0][0] if date_column(item) else None,
            "earlier": periods.shifted(plan["period"], plan["compare"]) if plan["compare"] else None,
            "metrics": [{"id": m, "name": names[m], "format": metrics[m]["format"], "currency": item["info"]["currency"]} for m in plan["metrics"]]}


def _later(key: tuple, plan: dict, earlier: dict) -> tuple:
    """Moves a date group of the earlier period to the place that it is compared with."""
    months = 12 if plan["compare"] == "prev_year" else None
    start, first = date.fromisoformat(plan["period"]["start"]), date.fromisoformat(earlier["start"])
    if months is None:
        months = (start.year - first.year) * 12 + start.month - first.month
    out = []
    for value, b in zip(key, plan["by"]):
        if value is None or not b["grain"]:
            out.append(value)
        elif b["grain"] == "month":
            y, m = map(int, value.split("-"))
            out.append(periods.add_months(date(y, m, 1), months).isoformat()[:7])
        elif b["grain"] == "year":
            out.append(str(int(value) + max(1, months // 12)))
        elif b["grain"] == "quarter":
            y, n = int(value[:4]), int(value[-1])
            y, n = divmod(y * 4 + n - 1 + months // 3, 4)
            out.append(f"{y:04d}-Q{n + 1}")
        else:
            d = date.fromisoformat(value)
            if plan["compare"] == "prev_year" and b["grain"] == "day":
                try:
                    out.append(d.replace(year=d.year + 1).isoformat())
                except ValueError:
                    out.append(None)
            else:
                shift = (start - first).days
                out.append((d + timedelta(days=shift if b["grain"] == "day" else round(shift / 7) * 7)).isoformat())
    return tuple(out)
