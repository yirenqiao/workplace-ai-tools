"""How often does a request in words become the right flow? The requests were written by an AI that never saw this program or its prompts.

    GENBA_AI_HOME=<folder with a model> python scripts/quality.py [dev|test|test2] [--model qwen3.5-4b] [--only id,id] [--save file]

dev: used while the prompt was written. test: run once after that; its mistakes became the rules in mend.py. test2: new cases, run once after those
rules had stood still. The numbers of both first runs are in the README.
What counts is not the look of the flow but what it does: it is run on the files of the case, and the folder afterwards is compared.
"""
from __future__ import annotations

import argparse
import datetime as dt
import io
import json
import os
import shutil
import sys
import tempfile
import time
import zipfile
from pathlib import Path

from ai_core.core import Core
from ai_core.errors import AIError

from flowforge import ai, apply, engine, rehearse, table
from flowforge import flow as flows
from flowforge.space import Space

HERE = Path(__file__).resolve().parents[1]


RAW: list = []          # what the model really wrote, before the rules
_shape = ai.shape


def _seen(raw, *args):
    RAW.append(json.loads(json.dumps(raw)))
    return _shape(raw, *args)


ai.shape = _seen


def build(root: Path, files: list[dict], now: dt.datetime) -> None:
    for f in files:
        p = root / f["path"]
        p.parent.mkdir(parents=True, exist_ok=True)
        if "rows" in f:
            p.write_bytes(table.to_bytes(table.Table([str(h) for h in f["rows"][0]], f["rows"][1:]), p.suffix[1:].lower(), now))
        else:
            p.write_text(f.get("text", "dummy"), encoding="utf-8")
        os.utime(p, (dt.datetime.fromisoformat(f["modified"]).replace(hour=12).timestamp(),) * 2)


def _row(cells: list) -> tuple:
    out = []
    for c in cells:
        try:
            n = table.number(c)
            out.append(round(float(n), 2) if n is not None and not table.date(c) else table.plain(c))
        except ValueError:
            out.append(table.plain(c))
    return tuple("" if x is None else x for x in out)


def judge(root: Path, case: dict, flow: dict, remarks: dict) -> list[str]:
    """What differs from the folder that a careful assistant would have left."""
    want, wrong = case["expect"], []
    have = set(rehearse.tree(root))
    wrong += [f"missing {n}" for n in want.get("exist", []) if n not in have]
    wrong += [f"still there {n}" for n in want.get("gone", []) if n in have]
    allowed = {f["path"] for f in case["files"]} | set(want.get("exist", [])) | set(want.get("tables", {})) | set(want.get("texts", {})) | set(want.get("zips", {}))
    wrong += [f"extra {n}" for n in sorted(have - allowed)]
    for name, t in want.get("tables", {}).items():
        if name not in have:
            wrong.append(f"no table {name}")
            continue
        got = table.read(name, (root / name).read_bytes())
        rows, expected = [_row(r) for r in got.rows], [_row(r) for r in t["rows"]]
        if t.get("columns") and [table.same(h) for h in got.heads] != [table.same(h) for h in t["columns"]]:
            wrong.append(f"{name}: columns {got.heads}")
        elif not t.get("columns") and expected and len(got.heads) > len(expected[0]):
            rows = [(r[0], r[-1]) for r in rows]
        if (rows if t.get("ordered") else sorted(rows, key=str)) != (expected if t.get("ordered") else sorted(expected, key=str)):
            wrong.append(f"{name}: rows {rows[:3]} instead of {expected[:3]} ({len(rows)}/{len(expected)})")
    for name, parts in want.get("texts", {}).items():
        raw = (root / name).read_bytes() if name in have else b""
        if name.endswith(".eml"):
            import email
            from email.policy import default
            m = email.message_from_bytes(raw, policy=default)
            text = f"{m['To']}\n{m['Subject']}\n{m.get_body().get_content() if raw else ''}"
        else:
            text = raw.decode("utf-8-sig")
        flat = text.replace(",", "").replace("\r", "")
        wrong += [f"{name}: without 「{p}」" for p in parts if p.replace(",", "") not in flat]
    for name, inside in want.get("zips", {}).items():
        got = sorted(zipfile.ZipFile(io.BytesIO((root / name).read_bytes())).namelist()) if name in have else None
        if got != sorted(inside):
            wrong.append(f"{name}: holds {got}")
    if "schedule" in want and flow["schedule"] != want["schedule"]:
        wrong.append(f"schedule {flow['schedule']!r} instead of {want['schedule']!r}")
    if case.get("cannot") and not remarks["cannot"]:
        wrong.append("did not say what it cannot do")
    return wrong


def one(case: dict, draft: ai.Draft) -> dict:
    now = dt.datetime.fromisoformat(case["today"] + "T09:00:00")
    work = Path(tempfile.mkdtemp())
    out = {"id": case["id"], "lang": case["lang"], "level": case["level"], "wrong": [], "flow": None}
    try:
        root = work / "files"
        root.mkdir()
        build(root, case["files"], now)
        start = time.time()
        got = draft.make(case["say"], Space(root), now.date(), case["lang"])
        out["raw"] = RAW[-1]
        out |= {"seconds": round(time.time() - start), "flow": got["flow"], "remarks": got["remarks"]}
        out["rehearsed"] = rehearse.rehearse(got["flow"], work / "r", now, case["lang"])["ok"]
        r = engine.Run(got["flow"], Space(root), now, case["lang"]).work()
        if r.error:
            out["wrong"] = [f"stops: {r.error['code']} {r.error['params']}"]
            out["said"] = True          # the person is told before anything moves
        else:
            apply.run(Space(root), r, work / "journal")
            out["wrong"] = judge(root, case, got["flow"], got["remarks"])
    except AIError as exc:
        out["wrong"], out["said"] = [f"no draft: {exc.code} {exc.params}"], True
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("set", nargs="?", default="dev")
    p.add_argument("--model", default="qwen3.5-4b")
    p.add_argument("--only", default="")
    p.add_argument("--save", default="")
    a = p.parse_args()
    cases = json.loads((HERE / "tests/cases" / f"{a.set}.json").read_text(encoding="utf-8"))
    cases = [c for c in cases if not a.only or c["id"] in a.only.split(",")]
    core = Core("quality")
    core.runtime.start(a.model)
    done = []
    try:
        for c in cases:
            r = one(c, ai.Draft(core))
            done.append(r)
            print(r["id"], r["lang"], r["level"], f"{r.get('seconds', 0)}s", "OK" if not r["wrong"] else "", *(f"\n     {w}" for w in r["wrong"]), flush=True)
            if a.save:
                Path(a.save).write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        core.close()
    good = [r for r in done if not r["wrong"]]
    print(f"\n{len(good)} of {len(done)} right;", *(f"{lang} {sum(r['lang'] == lang for r in good)}/{sum(r['lang'] == lang for r in done)}" for lang in ("ja", "zh", "en")), *(f"level {n} {sum(r['level'] == n for r in good)}/{sum(r['level'] == n for r in done)}" for n in (1, 2, 3)),
          f"; wrong and told: {sum(bool(r.get('said')) for r in done if r['wrong'])}; wrong in silence: {sum(not r.get('said') for r in done if r['wrong'])}")


if __name__ == "__main__":
    sys.exit(main())
