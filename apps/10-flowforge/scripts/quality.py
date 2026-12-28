"""How often does a request in words become the right flow? The requests were written by an AI that never saw this program or its prompts.

    GENBA_AI_HOME=<folder with a model> python scripts/quality.py [en_a|en_b|en_c|dev|test|test2] [--model qwen3.5-4b] [--only id,id] [--part 2/5] [--save file] [--replay file]

en_a: 60 requests in English about the sample office, used while the English prompt and rules were made. en_b: 60 others, run once after that; its errors
were then repaired. en_c: 60 more by another writer, run once with the repaired rules.
dev, test, test2: older requests, most of them in Japanese, each with files of its own; test2 was the final run for the Japanese prompt and rules.
What counts is not the look of the flow but what it does: it is run on the files of the case, and the folder afterwards is compared.
--replay takes the answers of the model from a saved run: only the rules are tried again, in seconds and without a model.
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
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

from flowforge import ai, apply, engine, rehearse, samples, table
from flowforge.cron import Cron
from flowforge.space import Space

HERE = Path(__file__).resolve().parents[1]


class Heard:
    """Passes the questions on to the model and keeps every answer as it was written, before the rules. Without a model it says the saved answers again."""

    def __init__(self, gateway=None, said: list[str] | None = None):
        self.gateway, self.said, self.raw = gateway, list(said or []), []

    def run(self, *args, **more):
        if not self.gateway:
            text = self.said.pop(0) if len(self.said) > 1 else self.said[0]
            self.raw.append(text)
            yield {"type": "delta", "text": text}
            return
        text = ""
        try:
            for e in self.gateway.run(*args, **more):
                text += e["text"] if e["type"] == "delta" else ""
                yield e
        finally:
            self.raw.append(text)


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
            day = table.date(c)
            n = None if day else table.number(c)
            out.append(day.isoformat() if day and "/" in table.plain(c) else round(float(n), 2) if n is not None else table.plain(c))
        except ValueError:
            out.append(table.plain(c))
    return tuple("" if x is None else x for x in out)


def _plain(raw: bytes, name: str) -> str:
    """The words of a new text or mail file."""
    if not name.endswith(".eml"):
        return raw.decode("utf-8-sig")
    import email
    from email.policy import default
    m = email.message_from_bytes(raw, policy=default)
    return f"{m['To']}\n{m['Subject']}\n{m.get_body().get_content() if raw else ''}"


def _same_time(a: str, b: str) -> bool:
    """1-4 and 1,2,3,4 are the same days."""
    fields = lambda line: (c := Cron(line)) and (c.minute, c.hour, c.dom, c.month, c.dow)          # noqa: E731
    return a == b or bool(a and b) and fields(a) == fields(b)


def judge_office(root: Path, before: dict, case: dict, flow: dict, remarks: dict, notes: list[dict]) -> list[str]:
    """The sample office afterwards, compared with what the request asks for. A * in an expected name means that the request leaves it open."""
    want, wrong, now = case["expect"], [], rehearse._state(root)
    new, names = [n for n in now if n not in before], {}
    for n in sorted({*want.get("new", []), *want.get("tables", {}), *want.get("texts", {}), *want.get("zips", {})}, key=lambda n: "*" in n):
        names[n] = next((x for x in new if x not in names.values() and (fnmatch.fnmatchcase(x, n) or n == "*.eml" and x.endswith(".eml"))), None)
    wrong += [f"missing {n}" for n, x in names.items() if not x]
    wrong += [f"extra {n}" for n in new if n not in names.values()]
    wrong += [f"still there {n}" for n in want.get("gone", []) if n in now] + [f"gone {n}" for n in before if n not in now and n not in want.get("gone", [])]
    wrong += [f"changed {n}" for n in before if n in now and now[n][0] != before[n][0]]
    for n, t in want.get("tables", {}).items():
        if names[n]:
            got = table.read(names[n], (root / names[n]).read_bytes())
            rows, expected = [_row(r) for r in got.rows], [_row(r) for r in t["rows"]]
            if t.get("columns") and [table.same(h) for h in got.heads] != [table.same(h) for h in t["columns"]]:
                wrong.append(f"{n}: columns {got.heads}")
            if (rows if t.get("ordered") else sorted(rows, key=str)) != (expected if t.get("ordered") else sorted(expected, key=str)):
                wrong.append(f"{n}: rows {rows[:3]} instead of {expected[:3]} ({len(rows)}/{len(expected)})")
    for n, parts in want.get("texts", {}).items():
        text = _plain((root / names[n]).read_bytes(), names[n]).replace(",", "") if names[n] else ""
        wrong += [f"{n}: without {p!r}" for p in parts if names[n] and p.replace(",", "") not in text]
    for n, inside in want.get("zips", {}).items():
        got = sorted(zipfile.ZipFile(root / names[n]).namelist()) if names[n] else None
        if got is not None and got != sorted(inside):
            wrong.append(f"{n}: holds {got}")
    if "notice" in want:
        text = "\n".join(n["text"] for n in notes).replace(",", "")
        wrong += ([] if notes else ["no notice"]) + [f"notice without {p!r}: {text[:80]!r}" for p in want["notice"] if notes and p.replace(",", "") not in text]
    if not _same_time(flow["schedule"], want.get("schedule", "")):
        wrong.append(f"schedule {flow['schedule']!r} instead of {want.get('schedule', '')!r}")
    if case.get("cannot") and not remarks["cannot"]:
        wrong.append("did not say what it cannot do")
    return wrong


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
        text = _plain((root / name).read_bytes() if name in have else b"", name)
        flat = text.replace(",", "").replace("\r", "")
        wrong += [f"{name}: without {p!r}" for p in parts if p.replace(",", "") not in flat]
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
    now = dt.datetime.fromisoformat(case.get("today", "2026-12-14") + "T09:00:00")
    work = Path(tempfile.mkdtemp())
    lang, office = case.get("lang", "en"), "files" not in case
    out = {"id": case["id"], "lang": lang, "level": case["level"], "wrong": [], "flow": None}
    try:
        root = work / "files"
        root.mkdir()
        samples.fill(root, now) if office else build(root, case["files"], now)
        before, start = rehearse._state(root), time.time()
        got = draft.make(case["say"], Space(root), now.date(), lang)
        out |= {"seconds": round(time.time() - start), "flow": got["flow"], "remarks": got["remarks"]}
        out["rehearsed"] = rehearse.rehearse(got["flow"], work / "r", now, lang)["ok"]
        r = engine.Run(got["flow"], Space(root), now, lang).work()
        if r.error:
            out["wrong"] = [f"stops: {r.error['code']} {r.error['params']}"]
            out["said"] = True          # the person is told before anything moves
        else:
            apply.run(Space(root), r, work / "journal")
            out["wrong"] = judge_office(root, before, case, got["flow"], got["remarks"], r.notes) if office else judge(root, case, got["flow"], got["remarks"])
    except AIError as exc:
        out["wrong"], out["said"] = [f"no draft: {exc.code} {exc.params}"], True
    except Exception as exc:  # noqa: BLE001 - a crash is a wrong answer, and the other requests go on
        out["wrong"] = [f"crash: {exc!r}"]
    finally:
        shutil.rmtree(work, ignore_errors=True)
    return out


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("set", nargs="?", default="en_a")
    p.add_argument("--model", default="qwen3.5-4b")
    p.add_argument("--only", default="")
    p.add_argument("--part", default="1/1")
    p.add_argument("--save", default="")
    p.add_argument("--replay", default="")
    a = p.parse_args()
    cases = json.loads((HERE / "tests/cases" / f"{a.set}.json").read_text(encoding="utf-8"))
    cases = [c for c in cases if not a.only or c["id"] in a.only.split(",")]
    nth, of = map(int, a.part.split("/"))
    cases, done = cases[(nth - 1) * len(cases) // of:nth * len(cases) // of], []
    said = {r["id"]: r["raw"] for r in json.loads(Path(a.replay).read_text(encoding="utf-8"))} if a.replay else {}
    core = None if a.replay else Core("quality")
    if core:
        core.runtime.start(a.model)
    try:
        for c in cases:
            if a.replay and c["id"] not in said:
                continue
            heard = Heard(core and core.gateway, said.get(c["id"]))
            r = one(c, ai.Draft(type("With", (), {"gateway": heard})())) | {"raw": heard.raw}
            done.append(r)
            print(r["id"], r["lang"], r["level"], f"{r.get('seconds', 0)}s", "OK" if not r["wrong"] else "", *(f"\n     {w}" for w in r["wrong"]), flush=True)
            if a.save:
                Path(a.save).write_text(json.dumps(done, ensure_ascii=False, indent=1), encoding="utf-8")
    finally:
        if core:
            core.close()
    summary(done, {c["id"]: c for c in cases})


def summary(done: list[dict], cases: dict) -> None:
    good, bad = [r for r in done if not r["wrong"]], [r for r in done if r["wrong"]]
    share = lambda key, values: ", ".join(f"{key} {v} {sum(r[key] == v for r in good)}/{sum(r[key] == v for r in done)}" for v in values if any(r[key] == v for r in done))          # noqa: E731
    warned = lambda r: any((r.get("remarks") or {}).get(k) for k in ("open", "guessed", "odd")) or bool((r.get("remarks") or {}).get("cannot")) and not cases[r["id"]].get("cannot")          # noqa: E731
    told = [r for r in bad if r.get("said")]
    print(f"\n{len(good)} of {len(done)} right; {share('lang', ('en', 'ja', 'zh'))}; {share('level', (1, 2, 3))}")
    print(f"wrong: {len(told)} stop before anything runs, {sum(warned(r) for r in bad if r not in told)} come with a remark, {sum(not warned(r) for r in bad if r not in told)} are seen only by reading the list; right, but with a remark: {sum(warned(r) for r in good)}")
    times = sorted(r["seconds"] for r in done if r.get("seconds"))
    if times:
        print(f"seconds for one request: {times[0]} to {times[-1]}, in the middle {times[len(times) // 2]}")


if __name__ == "__main__":
    sys.exit(main())
