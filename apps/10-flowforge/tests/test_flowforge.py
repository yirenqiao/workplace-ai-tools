"""What counts here: nothing outside the chosen folder is ever touched, nothing runs that a person has not agreed to, and everything can be taken back."""
import ast
import datetime as dt
import io
import json
import os
import random
import re
import shutil
import sys
import zipfile
from decimal import Decimal
from pathlib import Path
from types import SimpleNamespace

import openpyxl
import pytest
from fastapi.testclient import TestClient

from ai_core.errors import AIError
from flowforge import ai, apply, cron, engine, flow, mcp_app, mend, rehearse, samples, say_when, table, tokens, words
from flowforge.desk import Desk
from flowforge.space import Overlay, Space, clean

NOW = dt.datetime(2026, 12, 14, 9, 0)
HERE = Path(flow.__file__).parent


def put(root, name, text="x", days=1.0):
    p = root / name
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text if isinstance(text, bytes) else text.encode())
    os.utime(p, ((NOW - dt.timedelta(days=days)).timestamp(),) * 2)
    return p


def steps(*items, schedule="", name="t"):
    """("find", {...}), ("move", {...}, "s1", "else") one after the other; the third part names other steps before it."""
    out = []
    for n, (do, *rest) in enumerate(items, 1):
        after = rest[1].split() if len(rest) > 1 and rest[1] is not None else [f"s{n - 1}"] if n > 1 else []
        out.append({"id": f"s{n}", "do": do, "set": rest[0] if rest else {}, "after": after, "when": rest[2] if len(rest) > 2 else "ok"})
    return flow.tidy({"name": name, "schedule": schedule, "steps": out})


def work(root, f, now=NOW):
    return engine.Run(f, Space(root), now).work()


def state(root):
    """Every file with contents and time, and every folder."""
    return {p.relative_to(root).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns) if p.is_file() else None for p in root.rglob("*")}


@pytest.fixture
def root(tmp_path):
    r = tmp_path / "work"
    r.mkdir()
    return r


@pytest.fixture
def desk(tmp_path):
    clock = {"now": NOW}
    d = Desk(tmp_path / "desk", now=lambda: clock["now"])
    d.clock = clock
    return d


@pytest.fixture
def ready(desk, root):
    """A folder with PDFs, and a rehearsed flow that sorts them."""
    for n in (1, 2, 3):
        put(root, f"in/bill_2026{n + 8:02d}10.pdf", f"bill {n}", n)
    put(root, "in/photo.png")
    fid = desk.add_flow(steps(("find", {"folder": "in", "names": "*.pdf"}), ("move", {"to": "done/{file_month}"})), desk.add_folder(str(root)), "en")
    assert desk.rehearse(fid)["ok"]
    return fid


# ---------------------------------------------------------------- nothing leaves the folder
@pytest.mark.parametrize("name", ["../x", "a/../../x", "..\\x", "/etc/x", "C:\\x", "C:x", "\\\\server\\share\\x", "a/..", "...", "\x00", "a\x07b", "con", "NUL.txt", "a/aux.csv", "COM1", "lpt9.log", "x.", "a?b", "a*b", "a:b", "x.txt:hidden", "", "/", "a" * 300, "．．/x"])
def test_names_that_lead_out_or_that_windows_forbids(name, root):
    if name == "．．/x":          # full-width dots are ordinary letters
        assert clean(name) == name
        return
    with pytest.raises(AIError):
        clean(name)
    if name == "a\x07b":          # taken out when the flow is read
        return
    f = steps(("find", {"names": "*"}), ("move", {"to": name}))
    put(root, "a.txt")
    before = state(root)
    r = work(root, f)
    assert r.state == "error" and not r.deeds and state(root) == before


@pytest.mark.skipif(sys.platform == "win32", reason="links need rights there; the junction test covers it")
def test_links_are_no_way_out(root, tmp_path):
    secret = tmp_path / "secret"
    put(secret, "salary.csv", "a,b\n1,2\n")
    (root / "link").symlink_to(secret)
    (root / "salary.csv").symlink_to(secret / "salary.csv")
    put(root, "a.txt")
    space = Space(root)
    assert [n.name for n in space.scan("", True)] == ["a.txt"] and space.folders() == []
    for f in (steps(("find", {"folder": "link"}), ("trash",)), steps(("find", {"names": "a.txt"}), ("move", {"to": "link"})), steps(("find", {"names": "a.txt"}), ("rename", {"name": "salary.csv", "clash": "replace"}))):
        r = work(root, f)
        assert r.state == "error" and r.error["code"] == "outside" or not any("salary.csv" == d["to"] for d in r.deeds)
    # the folder becomes a link after the person has agreed
    r = work(root, steps(("find", {"names": "a.txt"}), ("move", {"to": "later"})))
    (root / "later").symlink_to(secret)
    with pytest.raises(AIError):
        apply.run(space, r, tmp_path / "j")
    assert sorted(p.name for p in secret.iterdir()) == ["salary.csv"] and (root / "a.txt").exists()


@pytest.mark.skipif(sys.platform != "win32", reason="junctions exist only on Windows")
def test_junctions_are_no_way_out(root, tmp_path):
    import _winapi
    secret = tmp_path / "secret"
    put(secret, "salary.csv", "a,b\n1,2\n")
    try:
        _winapi.CreateJunction(str(secret), str(root / "link"))
    except OSError as exc:          # Wine
        pytest.skip(str(exc))
    put(root, "a.txt")
    assert [n.name for n in Space(root).scan("", True)] == ["a.txt"]
    r = work(root, steps(("find", {"names": "a.txt"}), ("move", {"to": "link"})))
    assert r.error["code"] == "outside"


def test_folders_that_nobody_may_hand_over(tmp_path, home):
    system = ["C:\\", os.environ.get("SystemRoot", "C:\\Windows"), "C:\\Program Files"] if sys.platform == "win32" else ["/", "/etc", "/usr/lib", "/var/lib"]
    for p in (*system, str(Path.home()), str(Path.home().parent), str(home), "relative", str(tmp_path / "missing"), ""):
        with pytest.raises(AIError):
            Space.choose(p)
    (tmp_path / "ok").mkdir()
    assert Space.choose(f'"{tmp_path / "ok"}"') == (tmp_path / "ok").resolve()


def test_the_program_has_no_means_to_run_commands_or_to_reach_the_network():
    """Not a matter of good behaviour: what is not imported cannot be called."""
    banned = {"subprocess", "socket", "http", "urllib.request", "httpx", "requests", "smtplib", "ftplib", "ctypes", "pty", "multiprocessing", "importlib", "runpy", "code", "webbrowser"}
    for file in HERE.glob("*.py"):
        for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""] if isinstance(node, ast.ImportFrom) else []
            assert not [n for n in names if n in banned or n.split(".")[0] in banned], (file.name, names)
            if isinstance(node, ast.Call):
                called = ast.unparse(node.func)
                assert called not in ("eval", "exec", "compile", "__import__") and not re.match(r"os\.(?:system|popen|startfile|exec|spawn|fork)", called), (file.name, called)
    assert set(flow.SPEC) == {"find", "move", "copy", "rename", "zip", "trash", "read", "keep", "dedupe", "sort", "sum", "save", "check", "note", "mail"}
    with pytest.raises(AIError) as e:
        flow.tidy({"steps": [{"do": "shell", "set": {"command": "rm -rf /"}}]})
    assert e.value.code == "step_unknown"


# ---------------------------------------------------------------- nothing runs that was not agreed to
def test_three_gates(desk, root, ready):
    before = state(root)
    other = desk.add_flow(desk.flow(ready)["flow"], desk.flow(ready)["folder"], "en")
    with pytest.raises(AIError) as e:
        desk.preview(other)
    assert e.value.code == "not_rehearsed"
    r = desk.run(desk.preview(ready))
    assert r["state"] == "waiting" and r["counts"]["move"] == 3 and state(root) == before          # rehearsed and looked at: still nothing has moved
    with pytest.raises(AIError) as e:
        desk.approve(r["id"], "0" * 64)
    assert e.value.code == "plan_changed" and state(root) == before
    done = desk.approve(r["id"], r["digest"])
    assert done["state"] == "done" and (root / "done/2026-09/bill_20260910.pdf").exists() and (root / "in/photo.png").exists() and len(rehearse.tree(root)) == 4
    with pytest.raises(AIError):
        desk.approve(r["id"], r["digest"])          # once is once
    changed = desk.change_flow(ready, {**desk.flow(ready)["flow"], "steps": desk.flow(ready)["flow"]["steps"][:1]})
    assert not changed["rehearsed"]


@pytest.mark.parametrize("how", ["new", "changed", "gone", "taken"])
def test_what_changed_since_the_look_stops_it(desk, root, ready, how):
    r = desk.run(desk.preview(ready))
    if how == "new":
        put(root, "in/late.pdf")
    elif how == "changed":
        put(root, "in/bill_20260910.pdf", "another text", 1)
    elif how == "gone":
        (root / "in/bill_20260910.pdf").unlink()
    else:
        put(root, "done/2026-09/bill_20260910.pdf", "older one")
    before = state(root)
    with pytest.raises(AIError) as e:
        desk.approve(r["id"], r["digest"])
    assert e.value.code == "plan_changed" and state(root) == before
    fresh = desk.run(r["id"])
    assert fresh["state"] == "waiting" and fresh["digest"] != r["digest"]
    assert desk.approve(r["id"], fresh["digest"])["state"] == "done"


def test_the_clock_only_looks(desk, root, ready):
    f = desk.flow(ready)["flow"] | {"schedule": "0 9 * * 1"}
    desk.change_flow(ready, f)
    desk.change_flow(ready, active=True)
    before = state(root)
    assert desk.tick() == []
    desk.clock["now"] = NOW + dt.timedelta(days=30, hours=1)          # four Mondays were missed
    ids = desk.tick()
    assert len(ids) == 1 and desk.run(ids[0])["state"] == "waiting" and state(root) == before
    assert desk.tick() == []
    desk.clock["now"] += dt.timedelta(days=7)
    second = desk.tick()
    assert desk.run(ids[0])["state"] == "replaced" and desk.run(second[0])["state"] == "waiting" and state(root) == before


def test_a_flow_that_changes_has_to_be_rehearsed_and_switched_on_again(desk, ready):
    f = desk.flow(ready)["flow"]
    with pytest.raises(AIError) as e:
        desk.change_flow(ready, active=True)
    assert e.value.code == "no_schedule"
    desk.change_flow(ready, f | {"schedule": "0 9 * * 1"})
    assert desk.change_flow(ready, active=True)["next"] == "2026-12-21T09:00:00"
    assert desk.change_flow(ready, f | {"schedule": "0 9 * * 1", "name": "other name"})["active"]          # a name changes nothing
    f["steps"][1]["set"]["to"] = "elsewhere"
    changed = desk.change_flow(ready, f | {"schedule": "0 9 * * 1"})
    assert not changed["active"] and not changed["rehearsed"]


def test_a_flow_of_an_earlier_version_still_opens(desk, root, ready):
    """Saved before there were sizes and chosen columns: the new settings are filled in, and the flow is rehearsed once more."""
    old = desk.flow(ready)["flow"]
    for s in old["steps"]:
        s["set"].pop("bigger", None)
    desk._do("UPDATE flows SET flow=?, rehearsed=? WHERE id=?", (json.dumps(old), flow.version(old), ready))
    assert desk.flows()[0]["flow"]["steps"][0]["set"]["bigger"] is None and not desk.flow(ready)["rehearsed"] and desk.rehearse(ready)["ok"]
    assert desk.run(desk.preview(ready))["counts"]["move"] == 3


def test_other_programs_can_ask_but_not_agree(desk, ready, root):
    import asyncio
    server, before = mcp_app.create(desk), state(root)
    tools = {t.name for t in asyncio.run(server.list_tools())}
    assert tools == {"flows", "waiting", "ask_for_a_look"} == {t["name"] for t in mcp_app.TOOLS}
    asyncio.run(server.call_tool("ask_for_a_look", {"flow_id": ready}))
    assert [r["by"] for r in desk.runs(states=("waiting",))] == ["mcp"] and state(root) == before


# ---------------------------------------------------------------- everything can be taken back
def everything(root):
    """A flow with every kind of deed: move over an old file, copy, zip and clear away, trash, write, rename."""
    for n in range(4):
        put(root, f"in/a{n}.txt", f"text {n}", n + 1)
    put(root, "out/a0.txt", "the one before")
    put(root, "old/x.log", "log", 50)
    put(root, "old/y.log", "log 2", 60)
    put(root, "tmp/junk.bak", "junk")
    put(root, "t/data.csv", "Branch,Amount\nDunmere,100\nWexcliffe,200\n")
    put(root, "t/result.csv", "old result")
    return steps(("find", {"folder": "in", "names": "a*.txt"}), ("move", {"to": "out", "clash": "replace"}), ("rename", {"name": "{n}_{name}"}), ("copy", {"to": "copies/{today}/deep"}),
                 ("find", {"folder": "old", "names": "*.log"}, ""), ("zip", {"name": "pack/logs.zip", "remove": True}), ("find", {"folder": "tmp"}, ""), ("trash",),
                 ("find", {"folder": "t", "names": "data.csv"}, ""), ("read",), ("sum", {"by": ["Branch"], "columns": ["Amount"]}), ("save", {"name": "t/result.csv", "clash": "replace"}), ("note", {"text": "{count}", "name": "note.txt"}))


def test_undo_after_everything(root, tmp_path):
    f = everything(root)
    before, r = state(root), work(root, f)
    assert r.state == "ready" and {d["do"] for d in r.deeds} == {"move", "copy", "zip", "trash", "write"} and state(root) == before
    apply.run(Space(root), r, tmp_path / "j")
    assert (root / "out/001_a0.txt").read_text() == "text 0" and not (root / "old/x.log").exists() and "Dunmere,100" in (root / "t/result.csv").read_text(encoding="utf-8-sig")
    assert zipfile.ZipFile(root / "pack/logs.zip").namelist() == ["x.log", "y.log"]
    assert apply.take_back(root, apply.Journal(tmp_path / "j")) == []
    assert state(root) == before


@pytest.mark.parametrize("late", [False, True], ids=["before the file changed", "after it"])
def test_power_cut_at_every_single_deed(root, tmp_path, late):
    f = everything(root)
    before, r = state(root), work(root, f)
    for n in range(len(r.deeds)):
        with pytest.raises(KeyboardInterrupt):
            apply.run(Space(root), r, tmp_path / f"j{n}", stop_after=n, late=late)
        assert n == 0 and not late or state(root) != before
        with open(tmp_path / f"j{n}" / "journal.jsonl", "a") as torn:
            torn.write('{"n": 99, "do": "mo')          # the last line is only half on the disk
        assert apply.recover(tmp_path / f"j{n}") == [], n
        assert state(root) == before, n
        assert apply.recover(tmp_path / f"j{n}") is None


def test_a_deed_that_fails_takes_all_back(root, tmp_path, monkeypatch):
    f = everything(root)
    before, r = state(root), work(root, f)
    real, count = os.replace, {"n": 0}

    def sometimes(a, b):
        count["n"] += 1
        if count["n"] == 7:
            raise PermissionError(13, "in use")
        return real(a, b)
    monkeypatch.setattr(apply.os, "replace", sometimes)
    with pytest.raises(AIError) as e:
        apply.run(Space(root), r, tmp_path / "j")
    assert e.value.code == "file_locked" and e.value.params["left"] == [] and state(root) == before


def test_the_program_starts_again_after_a_power_cut(desk, root, ready, monkeypatch):
    before, r = state(root), desk.run(desk.preview(ready))
    real = apply.run
    monkeypatch.setattr(apply, "run", lambda s, x, j: real(s, x, j, stop_after=1))
    with pytest.raises(KeyboardInterrupt):
        desk.approve(r["id"], r["digest"])
    assert state(root) != before
    again = Desk(desk.folder, now=desk.now)
    assert again.recovered == 1 and state(root) == before and again.run(r["id"])["error"]["code"] == "power_cut"


def test_undo_leaves_alone_what_a_person_did_since(desk, root, ready):
    r = desk.run(desk.preview(ready))
    desk.approve(r["id"], r["digest"])
    put(root, "done/2026-09/bill_20260910.pdf", "corrected by hand", 0)
    put(root, "in/bill_20261010.pdf", "a new one with the old name", 0)
    left = desk.undo(r["id"])["left"]
    assert (root / "done/2026-09/bill_20260910.pdf").read_text() == "corrected by hand" and (root / "in/bill_20260910.pdf").read_text() == "bill 1"
    assert (root / "in/bill_20261010.pdf").read_text() == "a new one with the old name" and (root / "done/2026-10/bill_20261010.pdf").exists()
    assert {(x["code"], x["name"]) for x in left} == {("changed_since", "done/2026-09/bill_20260910.pdf"), ("place_taken", "in/bill_20261010.pdf")}
    assert (root / "in/bill_20261110.pdf").exists() and not (root / "done/2026-11").exists()
    with pytest.raises(AIError):
        desk.undo(r["id"])


def test_random_flows_do_exactly_what_was_shown(root, tmp_path):
    """300 flows out of a hat: what the picture says is what the disk shows afterwards, and undo brings back every byte and every time."""
    rnd, ran = random.Random(10), 0
    for n in range(300):
        shutil.rmtree(root)
        for i in range(rnd.randint(3, 9)):
            put(root, rnd.choice(["", "a/", "b/", "a/c/"]) + rnd.choice(["x", "y", "Z", "Café", "r 1"]) + rnd.choice([".txt", ".csv", ".pdf"]), rnd.choice(["k,v\n1,2\n", "k,v\n3,4\n5,6\n"]), rnd.randint(0, 200))
        items = []
        for _ in range(rnd.randint(1, 3)):
            items.append(("find", {"folder": rnd.choice(["", "a", "b"]), "names": rnd.choice(["*", "*.txt", "*.csv", "x*;y*", "*;!x*"]), "deep": rnd.random() < .5, "older": rnd.choice([None, 30])}, ""))
            for _ in range(rnd.randint(1, 3)):
                clash = {"clash": rnd.choice(["number", "skip", "replace"])}
                items.append(rnd.choice([("move", {"to": rnd.choice(["b", "new/{file_month}", "a"])} | clash), ("copy", {"to": rnd.choice(["b", "c/d"])} | clash), ("rename", {"name": rnd.choice(["n{n}", "{name}_old", "same", "X"])} | clash),
                                         ("zip", {"name": rnd.choice(["p.zip", "a/q.zip"]), "remove": rnd.random() < .5} | clash), ("trash", {})]))
        f = steps(*items)
        if (root / "a").exists() is False or (root / "b").exists() is False:
            (root / "a").mkdir(parents=True, exist_ok=True)
            (root / "b").mkdir(exist_ok=True)
        before = state(root)
        run = engine.Run(f, Space(root), NOW)
        r = run.work()
        assert state(root) == before
        if r.state != "ready":
            continue
        ran += 1
        shown = {m.name for m in run.paper.scan("", True)}
        apply.run(Space(root), r, tmp_path / f"j{n}")
        assert {p for p, v in state(root).items() if v} == shown, f
        assert apply.take_back(root, apply.Journal(tmp_path / f"j{n}")) == [], f
        assert state(root) == before, f
        shutil.rmtree(tmp_path / f"j{n}")
    assert ran > 200, ran


# ---------------------------------------------------------------- the rehearsal
@pytest.mark.parametrize("lang", ["ja", "zh", "en"])
@pytest.mark.parametrize("name", samples.TEMPLATES)
def test_every_template_rehearses_runs_and_comes_back(desk, lang, name):
    desk.ensure_samples(lang)
    folder = next(f for f in desk.folders(lang) if f["sample"])
    fid = desk.add_flow(samples.template(name, lang), folder["id"], lang)
    before = state(Path(folder["path"]))
    out = desk.rehearse(fid)
    assert out["ok"] and out["undone"] and state(Path(folder["path"])) == before and not list((desk.folder / "rehearsal").iterdir())
    r = desk.run(desk.preview(fid))
    assert r["state"] == "waiting" and r["flow"]["steps"]
    desk.approve(r["id"], r["digest"])
    assert desk.undo(r["id"])["left"] == [] and state(Path(folder["path"])) == before
    assert samples.near(words.of(lang)(f"tpl.{name}_say") + "!", lang)[0]["name"] == name


def test_the_other_days(tmp_path):
    f = steps(("find", {"names": "*.csv"}), ("read",), ("sum", {"by": ["Branch"], "columns": ["Amount"]}), ("save", {"name": "sum.csv"}))
    out = rehearse.rehearse(f, tmp_path / "r", NOW)
    days = {d["code"]: d for d in out["days"]}
    assert out["ok"] and days["no_files"]["state"] == "nothing" and days["again"]["own"] == ["sum.csv"]          # tomorrow it would add up its own result
    assert days["other_heading"]["error"]["code"] == "heads_differ" and days["odd_number"]["error"]["code"] == "not_a_number"
    assert "sum.csv" in out["after"] and "sum.csv" not in out["before"]


def test_the_rehearsal_uses_headings_of_the_real_files_but_no_values(desk, root):
    put(root, "s/list.csv", "Staff no.,Department,Full name,Overtime\n1,Catering,Secret Person,31\n")
    fid = desk.add_flow(steps(("find", {"folder": "s", "names": "*.csv"}), ("read",), ("sum", {"by": ["Department"], "columns": ["Overtime"]}), ("save", {"name": "out.xlsx"})), desk.add_folder(str(root)), "en")
    out = desk.rehearse(fid)
    shown = json.dumps(out, ensure_ascii=False)
    assert out["like"] and out["ok"] and "Full name" in shown and "Secret" not in shown and "Catering" not in shown


def test_a_rehearsal_has_files_that_are_too_small_or_left_out(tmp_path):
    f = steps(("find", {"names": "*report*;!*draft*", "bigger": 10}), ("move", {"to": "Big"}))
    out = rehearse.rehearse(f, tmp_path / "r", NOW)
    moved = [d["from"] for d in out["result"]["deeds"]]
    assert out["ok"] and moved and all("report" in n and "draft" not in n for n in moved) and any("draft" in n for n in out["after"]) and "Sample A2 report.pdf" in out["after"]


# ---------------------------------------------------------------- tables as offices keep them
def test_a_table_with_a_title_a_total_and_all_kinds_of_numbers(root):
    book = openpyxl.Workbook()
    for r in (["Sales in November"], [], ["Date", "Branch", "Amount (£)"], [dt.date(2026, 11, 2), "Dunmere", "£1,200.50"], ["03/11/2026", "Wexcliffe", 300], [dt.date(2026, 11, 4), "Dunmere", "(200)"], [dt.date(2026, 11, 5), "Dunmere", "–"], ["Grand total", None, 1300.5]):
        book.active.append(r)
    out = io.BytesIO()
    book.save(out)
    put(root, "s.xlsx", out.getvalue())
    r = work(root, steps(("find", {"names": "s.xlsx"}), ("read",), ("sum", {"by": ["Branch"], "columns": ["Amount"], "total": True}), ("save", {"name": "o.xlsx"}), ("note", {"text": "{sum:Amount} / {table}"})))
    assert r.state == "ready" and r.steps["s2"]["notes"] == [("totals_left_out", {"n": 1, "name": "s.xlsx"})] and r.notes[0]["text"].startswith("1,300.50 / Branch / Amount (£)\nDunmere / 1,000.50\nWexcliffe / 300")
    sheet = openpyxl.load_workbook(io.BytesIO(next(iter(r.contents.values())))).active
    assert [[c.value for c in row] for row in sheet.iter_rows()] == [["Branch", "Amount (£)"], ["Dunmere", 1000.5], ["Wexcliffe", 300], ["Total", 1300.5]] and sheet["B2"].number_format == "#,##0.00"


@pytest.mark.parametrize("text, n", [("1,200", 1200), ("£1,200.50", 1200.5), ("-£5", -5), ("£-5", -5), ("(300)", -300), ("(£300.00)", -300), ("1,000 GBP", 1000), ("45 hours", 45), ("3 boxes", 3), ("-5.5", -5.5), ("0", 0), ("12kg", 12), ("", None), ("–", None), ("n/a", None),
                                     ("１２００", 1200), ("¥1,200", 1200), ("△1,000円", -1000)])
def test_numbers(text, n):
    assert table.number(text) == (None if n is None else Decimal(str(n)))


@pytest.mark.parametrize("text", ["tbd", "1,20", "12/3", "Unit 1", "(300", "1.2.3", "50p", "10-12", "2 of 3", "未定", "10時"])
def test_no_numbers(text):
    with pytest.raises(ValueError):
        table.number(text)


@pytest.mark.parametrize("text, day", [("14/12/2026", "2026-12-14"), ("14 Dec 2026", "2026-12-14"), ("Mon 14 December 2026", "2026-12-14"), ("14-Dec-26", "2026-12-14"), ("2026-12-14", "2026-12-14"), ("14/12/2026 10:30", "2026-12-14"), ("December 2026", "2026-12-01"), ("2026年12月2日", "2026-12-02"),
                                       ("31/02/2026", None), ("12.50", None), ("2315.5", None), ("2026.11", None), ("1,200", None), ("BT-2207", None), ("tomorrow", None)])
def test_dates_in_cells(text, day):
    assert table.date(text) == (dt.date.fromisoformat(day) if day else None)


def test_amounts_are_not_taken_for_years(root):
    """£2,682.50 once stood behind £5,670 and in front of everything else: 2682.5 was read as May of the year 2682."""
    put(root, "a.csv", "Item,Amount\na,2682.5\nb,5670\nc,1522.35\nd,2026.11\n")
    r = work(root, steps(("find", {"names": "a.csv"}), ("read",), ("sort", {"column": "Amount", "down": True}), ("save", {"name": "b.csv"})))
    assert next(iter(r.contents.values())).decode("utf-8-sig").split() == ["Item,Amount", "b,5670", "a,2682.5", "d,2026.11", "c,1522.35"]
    assert table.date(Decimal("2682.5")) is None and table.date(20261214) == dt.date(2026, 12, 14)


def test_dates_written_in_two_ways_come_out_in_one(root):
    """A CSV with 02/11/2026 and an Excel file with real dates, joined: one kind of date in the new file, and real ones in Excel."""
    put(root, "a.csv", "Date,Amount\n02/11/2026,5\n09/11/2026,7\n")
    put(root, "b.xlsx", table.to_bytes(table.Table(["Date", "Amount"], [[dt.date(2026, 11, 3), 6]]), "xlsx", NOW))
    f = steps(("find", {"names": "a.csv;b.xlsx"}), ("read",), ("sort", {"column": "Date"}), ("save", {"name": "c.csv"}), ("save", {"name": "c.xlsx"}))
    text, book = work(root, f).contents.values()          # the same table twice, but each file in its own form
    assert text.decode("utf-8-sig").split() == ["Date,Amount", "2026-11-02,5", "2026-11-03,6", "2026-11-09,7"]
    assert [c.value for c in openpyxl.load_workbook(io.BytesIO(book)).active["A"]] == ["Date", *(dt.datetime(2026, 11, d) for d in (2, 3, 9))]
    put(root, "d.csv", "Month,Amount\n2026-11,5\nNov 2026,6\n")
    assert next(iter(work(root, steps(("find", {"names": "d.csv"}), ("read",), ("save", {"name": "e.csv"}))).contents.values())).decode("utf-8-sig").split("\r\n")[1:3] == ["2026-11,5", "Nov 2026,6"]          # a month is no day


def test_pence_are_added_exactly_and_zeros_in_front_stay(root):
    put(root, "a.csv", "Code,Amount\n" + "00123,0.1\n" * 3)
    r = work(root, steps(("find", {"names": "a.csv"}), ("read",), ("sum", {"by": ["Code"], "columns": ["Amount"]}), ("save", {"name": "o.csv"})))
    assert next(iter(r.contents.values())).decode("utf-8-sig") == "Code,Amount\r\n00123,0.3\r\n"
    t = table.Table(["a", "b"], [["00123", "=1+1"], ["@cmd", "-5"]])
    sheet = openpyxl.load_workbook(io.BytesIO(table.to_bytes(t, "xlsx", NOW))).active
    assert sheet["A2"].value == "00123" and sheet["B2"].data_type == "s" and sheet["B3"].value == -5
    assert table.to_bytes(t, "csv", NOW).decode("utf-8-sig").splitlines()[1:] == ["00123,'=1+1", "'@cmd,-5"]


def test_files_from_other_programs_and_formulas():
    assert table.read("a.csv", "Item,Price\nCoffee – Café blend,£3.50\n".encode("cp1252")).rows == [["Coffee – Café blend", "£3.50"]]          # as Excel on a British PC writes it
    assert table.read("a.csv", "品名,数\n鉛筆,3\n".encode("cp932")).rows == [["鉛筆", "3"]]
    assert table.read("a.csv", "商品,数量,门店\n这个铅笔,3,东门\n".encode("gb18030")).heads == ["商品", "数量", "门店"]
    book = openpyxl.Workbook()
    book.active.append(["a", "b"])
    book.active.append([1, "=A2*2"])
    out = io.BytesIO()
    book.save(out)
    with pytest.raises(AIError) as e:
        table.read("a.xlsx", out.getvalue())
    assert e.value.code == "table_not_calculated"
    for name, raw, code in (("a.xlsx", b"no zip", "table_broken"), ("a.csv", b"", "table_empty"), ("a.pdf", b"%PDF", "table_kind")):
        with pytest.raises(AIError) as e:
            table.read(name, raw)
        assert e.value.code == code


SHOPS = "Branch,Amount,Date\nDunmere,5,30/11/2026\nWexcliffe,£10,1 Dec 2026\nDunmere,,2026-12-02\nDunmere East,7,01/10/2026\n"


@pytest.mark.parametrize("op, value, n", [("=", "Dunmere", 2), ("!=", "Dunmere", 2), ("contains", "dunmere", 3), ("empty", "", 0)])
def test_keeping_rows_by_text(root, op, value, n):
    put(root, "a.csv", SHOPS)
    assert work(root, steps(("find", {"names": "a.csv"}), ("read",), ("keep", {"column": "Branch", "op": op, "value": value}))).steps["s3"]["n"] == n


@pytest.mark.parametrize("column, op, value, n", [("Amount", ">=", "7", 2), ("Amount", "<", "£10", 2), ("Amount", "empty", "", 1), ("Date", "month", "{month}", 2), ("Date", "month", "{last_month}", 1), ("Date", ">=", "1 December 2026", 2), ("Date", "<", "{today}", 4)])
def test_keeping_rows_by_number_and_date(root, column, op, value, n):
    put(root, "a.csv", SHOPS)
    assert work(root, steps(("find", {"names": "a.csv"}), ("read",), ("keep", {"column": column, "op": op, "value": value}))).steps["s3"]["n"] == n


def test_only_some_columns(root):
    put(root, "a.csv", "Name,Hours,Pay\nTom,45,900\nAisha,12,300\n")
    r = work(root, steps(("find", {"names": "a.csv"}), ("read",), ("save", {"name": "o.csv", "columns": ["Pay", "Name"]}), ("save", {"name": "{value}.csv", "split": "Name", "columns": ["Hours"]})))
    assert [x.decode("utf-8-sig").split() for x in r.contents.values()] == [["Pay,Name", "900,Tom", "300,Aisha"], ["Hours", "45"], ["Hours", "12"]]
    assert work(root, steps(("find", {"names": "a.csv"}), ("read",), ("save", {"name": "o.csv", "columns": ["Names"]}))).error["fixes"][0]["value"] == ["Name"]


def test_files_by_size_and_files_left_out(root):
    put(root, "film.mp4", b"0" * 1048576 * 2)
    for n in ("Lease_draft.pdf", "Lease_final.pdf", "Stock list.xlsx", "List of stock.xlsx", "memo.txt"):
        put(root, n)
    found = lambda **v: work(root, steps(("find", v), ("note", {"text": "x"}))).steps["s1"]["files"]          # noqa: E731
    assert found(bigger=1) == ["film.mp4"] and found(bigger=2) == []
    assert found(names="*.pdf;!*DRAFT*") == ["Lease_final.pdf"] and found(names="!*.pdf; !film*") == ["List of stock.xlsx", "memo.txt", "Stock list.xlsx"]
    assert found(names="Stock list*") == ["Stock list.xlsx"] and found(names="memo") == ["memo.txt"] and found(names="pdf") == found(names="*.pdf") == ["Lease_draft.pdf", "Lease_final.pdf"] and found(names="*.mp4 *.txt") == ["film.mp4", "memo.txt"]


def test_one_file_per_value_and_sorting(root):
    put(root, "a.csv", "Unit,Amount\n4/1,5\nWest,10\n4/1,\nWest,9\n")
    r = work(root, steps(("find", {"names": "a.csv"}), ("read",), ("sort", {"column": "Amount", "down": True}), ("save", {"name": "Units/{value}.csv", "split": "Unit"})))
    assert [d["to"] for d in r.deeds] == ["Units/West.csv", "Units/4_1.csv"]
    assert [x.decode("utf-8-sig").split() for x in r.contents.values()] == [["Unit,Amount", "West,10", "West,9"], ["Unit,Amount", "4/1,5", "4/1,"]]


# ---------------------------------------------------------------- ways, mistakes, and how to mend them
def test_the_two_ways_behind_a_check(root):
    f = steps(("find", {"names": "*.txt"}), ("check", {"what": "files", "op": ">=", "n": 2}), ("move", {"to": "ok"}), ("note", {"text": "only {count}", "name": "few.txt"}, "s2", "else"), ("note", {"text": "end"}, "s3 s4"))
    put(root, "a.txt")
    r = work(root, f)
    assert [s["state"] for s in r.steps.values()] == ["done", "done", "skipped", "done", "done"] and [n["text"] for n in r.notes] == ["only 1", "end"]
    put(root, "b.txt")
    r = work(root, f)
    assert [s["state"] for s in r.steps.values()] == ["done", "done", "done", "skipped", "done"] and len(r.deeds) == 2


def test_months_go_by_the_calendar():
    assert engine.back(dt.datetime(2026, 3, 31), 1, "month") == dt.datetime(2026, 2, 28) and engine.back(dt.datetime(2028, 2, 29), 1, "year") == dt.datetime(2027, 2, 28)
    assert engine.back(NOW, 3, "month") == dt.datetime(2026, 9, 14, 9) and engine.back(NOW, 2, "week") == dt.datetime(2026, 11, 30, 9)


@pytest.mark.parametrize("change, code, fix, value", [
    ({"s3": {"columns": ["Amount paid"]}}, "no_column", "columns", ["Amount"]), ({"s1": {"folder": "Somewhere/else", "names": "*"}}, "folder_missing", None, None), ({"s1": {"folder": "Sale"}}, "folder_missing", "folder", "Sales"),
    ({"s3": {"columns": ["Remarks"]}}, "not_a_number", "odd", "skip"), ({"s4": {"name": "a/b.csv", "clash": "stop"}}, "name_taken", "clash", "number")])
def test_mistakes_come_with_a_way_to_mend_them(root, change, code, fix, value):
    put(root, "Sales/a.csv", "Branch,Amount (£),Remarks\nDunmere,5,urgent\nWexcliffe,6,\n")
    put(root, "a/b.csv")
    f = steps(("find", {"folder": "Sales", "names": "*.csv"}), ("read",), ("sum", {"by": ["Branch"], "columns": ["Amount"]}), ("save", {"name": "o.csv"}))
    for s in f["steps"]:
        s["set"] |= change.get(s["id"], {})
    r = work(root, f)
    assert r.state == "error" and r.error["code"] == code and not r.deeds
    if not fix:
        assert r.error["fixes"] == []
        return
    mend = r.error["fixes"][0]
    assert mend["field"] == fix
    if code != "no_column":
        assert mend["value"] == value
    next(s for s in f["steps"] if s["id"] == mend["step"])["set"][mend["field"]] = mend["value"]
    assert work(root, f).state == "ready"


def test_an_open_excel_file_is_named(root):
    put(root, "a.xlsx", table.to_bytes(table.Table(["a", "b"], [[1, 2]]), "xlsx", NOW))
    put(root, "~$a.xlsx")
    r = work(root, steps(("find", {"names": "*.xlsx"}), ("read",), ("save", {"name": "b.csv"})))
    assert r.error["code"] == "file_open" and r.steps["s1"]["of"] == 1


def test_all_mistakes_of_a_flow_at_once():
    f = flow.tidy({"steps": [{"id": "a", "do": "move", "set": {"to": "", "nonsense": 1}}, {"id": "b", "do": "sum", "after": ["zz"], "set": {"how": "median"}}, {"id": "c", "do": "save", "set": {"name": "x.docx"}, "when": "else"}, {"id": "d", "do": "note", "set": {"text": "{command}"}}]})
    codes = {(p["step"], p["code"]) for p in flow.problems(f)}
    assert {("a", "odd_value"), ("a", "empty"), ("a", "needs_files"), ("b", "odd_value"), ("b", "after_missing"), ("b", "needs_table"), ("b", "empty"), ("c", "save_kind"), ("c", "else_without_check"), ("d", "unknown_token")} <= codes
    ring = flow.tidy({"steps": [{"id": "a", "do": "find", "after": ["b"]}, {"id": "b", "do": "trash", "after": ["a"]}]})
    assert [p["code"] for p in flow.problems(ring)] == ["flow_circle"] and engine.Run(ring, Space("."), NOW).work().state == "error"
    for bad in ({}, {"steps": 3}, {"steps": [None]}, {"steps": [{"do": "find"}] * 40}, [], {"steps": [{"do": "find", "id": "a"}, {"do": "find", "id": "a"}]}):
        with pytest.raises(AIError):
            flow.tidy(bad)


def test_a_mail_is_only_a_draft(root):
    import email
    from email.policy import default
    put(root, "a.csv", "Item,Quantity\nCopy paper,3\n")
    f = steps(("find", {"names": "a.csv"}), ("read",), ("mail", {"to": "a@example.com", "subject": "Order of {count} items\nBcc: evil@example.com", "text": "{table}", "name": "m/{today}", "attach": True}))
    r = work(root, f)
    m = email.message_from_bytes(next(iter(r.contents.values())), policy=default)
    assert m["X-Unsent"] == "1" and m["To"] == "a@example.com" and m["Subject"] == "Order of 1 item Bcc: evil@example.com" and m["Bcc"] is None and "Copy paper / 3" in m.get_body().get_content()
    assert [a.get_filename() for a in m.iter_attachments()] == ["a.csv"] and work(root, f).digest() == r.digest()
    f["steps"][2]["set"]["to"] = "nobody"
    assert work(root, f).error["code"] == "bad_address"


# ---------------------------------------------------------------- dates and schedules
@pytest.mark.parametrize("text, after, then", [
    ("0 9 * * 1", "2026-12-14T09:00", "2026-12-21T09:00"), ("30 8 1 * *", "2026-12-14T09:00", "2027-01-01T08:30"), ("0 18 L * *", "2027-02-01T00:00", "2027-02-28T18:00"), ("0 18 L 2 *", "2027-03-01T00:00", "2028-02-29T18:00"),
    ("*/15 9-17 * * mon-fri", "2026-12-18T17:45", "2026-12-21T09:00"), ("0 0 29 2 *", "2026-01-01T00:00", "2028-02-29T00:00"), ("0 9 13 * 5", "2026-12-14T09:00", "2026-12-18T09:00"), ("5 0 * 8 7", "2026-12-14T09:00", "2027-08-01T00:05"),
    ("0 9 LW * *", "2026-12-14T09:00", "2026-12-31T09:00"), ("0 9 LW * *", "2027-01-01T00:00", "2027-01-29T09:00"), ("0 9 LW 2 *", "2026-12-14T09:00", "2027-02-26T09:00"), ("30 9,16 * * *", "2026-12-14T09:30", "2026-12-14T16:30")])
def test_cron(text, after, then):
    assert cron.Cron(text).next(dt.datetime.fromisoformat(after)) == dt.datetime.fromisoformat(then)


@pytest.mark.parametrize("text", ["", "* * * *", "60 * * * *", "* 24 * * *", "* * 0 * *", "* * * 13 *", "* * * * 8", "a * * * *", "5-1 * * * *", "*/0 * * * *", "0 0 30 2 *", "0 0 * * * *", "-1 * * * *", "+5 * * * *", "0 9 1-LW * *"])
def test_no_cron(text):
    with pytest.raises(AIError):
        cron.Cron(text)


@pytest.mark.parametrize("text", ["", "0 9 * * *", "30 8 * * 1-5", "0 17 * * 1,3", "5 10 25 * *", "0 18 L * *", "0 16 LW * *", "0 9,12,16 * * 1-5", "*/5 * * * *"])
def test_schedule_and_screen_say_the_same(text):
    assert cron.build(cron.simple(text)) == text


def test_two_times_in_one_day_need_the_same_minutes():
    assert cron.build({"every": "day", "time": "16:30", "more": ["09:30"]}) == "30 9,16 * * *"
    with pytest.raises(AIError) as e:
        cron.build({"every": "day", "time": "09:00", "more": ["16:30"]})
    assert e.value.code == "cron_minutes"


def test_dates_in_names():
    day = dt.date(2026, 12, 14)
    for name, want in (("Invoice_20261130", (2026, 11, 30)), ("Invoice 30-11-2026", (2026, 11, 30)), ("Quote 5 Nov 2026", (2026, 11, 5)), ("Sales_November_2026", (2026, 11, 1)), ("Minutes 3.12.2026 v2", (2026, 12, 3)), ("Order 2026-11", (2026, 11, 1)), ("Summary 2026", (2026, 12, 14)), ("31-02-2026", (2026, 12, 14)),
                       ("請求書_20261130", (2026, 11, 30)), ("Report 2026-11-05", (2026, 11, 5)), ("2026年11月分", (2026, 11, 1)), ("202610_sales", (2026, 10, 1)), ("Minutes", (2026, 12, 14)), ("0901234567890", (2026, 12, 14)), ("20261350", (2026, 12, 14))):
        assert tokens.date_of(name, day) == dt.date(*want), name
    assert tokens.fill("{today}/{name}", {"today": "{name}", "name": "x"}) == "{name}/x"          # one pass only
    assert tokens.of_day(day)["month_name"] == "December 2026" and tokens.of_day(day)["last_month_name"] == "November 2026" and tokens.of_file("Invoice 30-11-2026", ".pdf", day, 1)["file_month_name"] == "November 2026"


# ---------------------------------------------------------------- words -> flow, in English
@pytest.fixture(scope="module")
def office(tmp_path_factory):
    """What the program knows of the sample office."""
    place = tmp_path_factory.mktemp("office") / "s"
    samples.fill(place, NOW)
    return ai.look(Space(place))[1] | {"day": tokens.of_day(NOW.date())}


def draft(office, text, *items, when=None, cannot=()):
    """The list of the model -> the steps after the rules, and the remarks."""
    f, r = ai.shape({"name": "n", "when": when or {"every": "none"}, "steps": [{"if": "always", **i} for i in items], "cannot": list(cannot)}, text, office, "en")
    return [(s["do"], {k: v for k, v in s["set"].items() if v and v != flow.SPEC[s["do"]][k][1]}) for s in f["steps"]], r, f


def test_every_step_shows_the_words_it_came_from_in_english(office):
    text = "Move the PDFs in the Inbox to \"Done\". I would also love to have them in alphabetical order. And let the team know on Slack"
    got, r, f = draft(office, text, {"q": "the PDFs in the Inbox", "do": "find", "folder": "inbox", "names": "*.pdf", "age": "any"}, {"q": "Move the PDFs in the Inbox to \"Done\"", "do": "move", "to": "Done"}, {"q": "delete all", "do": "trash"}, {"q": "", "do": "format_disk"}, cannot=["let the team know on Slack"])
    assert got == [("find", {"folder": "Inbox", "names": "*.pdf"}), ("move", {"to": "Done"})] and r["guessed"] == [] and all(s["from"] in text for s in f["steps"])          # "delete all" was the idea of the model
    assert r["cannot"] == ["let the team know on Slack"] and r["open"] == ["I would also love to have them in alphabetical order"]


@pytest.mark.parametrize("text, find, want", [
    ("Zip the PDFs in Contracts, except the drafts", {"folder": "Contracts", "names": "*.pdf"}, {"folder": "Contracts", "names": "*.pdf;!*draft*"}), ("Zip everything in Contracts with 'final' in the name", {"folder": "Contracts", "names": "*"}, {"folder": "Contracts", "names": "*final*"}),
    ("Zip the files that are larger than 10 MB, wherever they are", {"folder": "", "names": "*"}, {"deep": True, "bigger": 10}), ("Zip the reports older than 90 days in Daily reports", {"folder": "Daily reports", "names": "*", "age": "newer", "age_n": 3, "age_unit": "month"}, {"folder": "Daily reports", "older": 90}),
    ("Zip whatever in Daily reports nobody has touched for a year", {"folder": "Daily reports", "names": "*"}, {"folder": "Daily reports", "older": 1, "unit": "year"}), ("Zip the reports from the last two weeks in Daily reports", {"folder": "Daily reports", "names": "Report_*"}, {"folder": "Daily reports", "names": "Report_*", "newer": 2, "unit": "week"}),
    ("Zip the PDFs that start with Invoice in the Inbox", {"folder": "Inbox", "names": "*"}, {"folder": "Inbox", "names": "Invoice*.pdf"}), ("Zip the scans", {"folder": "Inbox", "names": "scan*.pdf"}, {"folder": "Scans", "names": "scan*.pdf"})])
def test_which_files_are_meant(office, text, find, want):
    got, _, _ = draft(office, text, {"q": text, "do": "find", **find}, {"q": "Zip", "do": "zip", "name": "a.zip"})
    assert got[0] == ("find", want)


@pytest.mark.parametrize("text, names, want", [
    ("rows in the overtime table with overtime of 45 or more", "HR/Overtime_202611.xlsx", [("Overtime", ">=", "45")]), ("everybody who did more than 50 hours of overtime", "HR/Overtime_202611.xlsx", [("Overtime", ">", "50")]), ("fewer than five days left", "HR/Holiday.xlsx", [("Left", "<", "5")]),
    ("invoices with an amount over £1,000", "Finance/Unpaid invoices.csv", [("Amount", ">", "1000")]), ("invoices of more than £1,000 where the status is blank", "Finance/Unpaid invoices.csv", [("Amount", ">", "1000"), ("Status", "empty", "")]), ("the ones due before 1 December", "Finance/Unpaid invoices.csv", [("Due", "<", "2026-12-01")]),
    ("whatever is overdue", "Finance/Unpaid invoices.csv", [("Due", "<", "{today}")]), ("those with status Disputed", "Finance/Unpaid invoices.csv", [("Status", "=", "Disputed")]), ("items where In stock is below Reorder level", "Stock/Stock list.xlsx", [("In stock", "<", "[Reorder level]")]),
    ("drop everything with a quantity under 10", "Sales/Sales_Dunmere_202611.csv", [("Quantity", ">=", "10")]), ("amounts between £100 and £500", "Sales/Sales_Dunmere_202611.csv", [("Amount", ">=", "100"), ("Amount", "<=", "500")]), ("the date is in November", "Sales/Sales_Dunmere_202611.csv", [("Date", "month", "2026-11")]),
    ("everything for Hollowbrook Café before 10 November", "Sales/Sales_Dunmere_202611.csv", [("Customer", "=", "Hollowbrook Café"), ("Date", "<", "2026-11-10")]), ("only the travel lines", "Finance/Petty cash_202611.csv", [("Category", "=", "Travel")]), ("everything except the disputed ones", "Finance/Unpaid invoices.csv", [("Status", "!=", "Disputed")]),
    ("whatever has dropped below the reorder level", "Stock/Stock list.xlsx", [("In stock", "<", "[Reorder level]")]), ("who did no overtime", "HR/Overtime_202611.xlsx", [("Overtime", "=", "0")]), ("if the total amount is over £500, tell me", "Sales/Sales_Dunmere_202611.csv", []), ("save it as Amount over 500.xlsx", "Sales/Sales_Dunmere_202611.csv", []), ("add up the amount per customer", "Sales/Sales_Dunmere_202611.csv", [])])
def test_conditions_on_rows_in_english(office, text, names, want):
    known = office | {k: {names: office[k][names]} for k in ("heads", "cells")}
    assert [(c["column"], c["op"], c["value"]) for c in mend.conditions(text, known)] == want


def test_a_condition_goes_to_the_column_in_which_the_word_stands(office):
    got, _, _ = draft(office, "Save the paper cups we sold to hollowbrook in Dunmere as a.xlsx", {"q": "in Dunmere", "do": "find", "folder": "Sales", "names": "Sales_Dunmere*"}, {"do": "read"}, {"q": "paper cups", "do": "keep", "column": "Customer", "op": "=", "value": "paper cups"},
                      {"q": "hollowbrook", "do": "keep", "column": "Customer", "op": "=", "value": "hollowbrook"}, {"q": "a.xlsx", "do": "save", "name": "a.xlsx"})
    assert [s for d, s in got if d == "keep"] == [{"column": "Item", "op": "contains", "value": "paper cups"}, {"column": "Customer", "op": "contains", "value": "hollowbrook"}]


@pytest.mark.parametrize("text, want", [("only the columns Name and Overtime", ["Name", "Overtime"]), ("with just the Overtime and Name columns", ["Overtime", "Name"]), ("name and department will do", ["Name", "Department"]), ("without the Department column", ["Name", "Overtime"]), ("I only need the Name column", ["Name"]),
                                        ("only those with overtime over 45", []), ("just overtime over 45, all columns", []), ("everybody, please", [])])
def test_only_some_columns_in_words(text, want):
    from flowforge import mend_en
    assert mend_en.columns_in(text, ["Name", "Department", "Overtime"]) == want


@pytest.mark.parametrize("text, want", [
    ("Zip them and post it in our Slack channel", ["post it in our Slack channel"]), ("Then email it to owen@example.com", ["email it to owen@example.com"]), ("print two copies, please", ["print two copies"]), ("Delete them for good", ["Delete them for good"]), ("Every other Friday, copy the scans", ["Every other Friday"]),
    ("look the prices up and put the price from the price list next to each item", ["put the price from the price list next to each item"]), ("save it as a PDF", []), ("save the table to PDF", ["save the table to PDF"]), ("take the total out of each PDF invoice", ["take the total out of each PDF invoice"]),
    ("draft an email to owen@example.com", []), ("I'll send it myself", []), ("don't send anything", []), ("send me a note when it is done", []), ("tell the sales teams nothing", []), ("Move Blueprint.pdf to Print jobs", [])])
def test_what_it_cannot_do_is_said(office, text, want):
    assert draft(office, text)[1]["cannot"] == want


@pytest.mark.parametrize("text, want", [
    ("If there are more than 4 PDFs, move them. If there are 4 or fewer, say so", [(">=", 5), ("<=", 4)]), ("If there are fewer than 5, tell me", [("<=", 4)]), ("if any are left, tell me; if not, do nothing", [(">=", 1), ("else", 0)]), ("If it comes to more than £200, tell me", [(">=", 200.01)]),
    ("Any scans? If so zip them, otherwise tell me", [(">=", 1), ("else", 0)]), ("If Scans is empty, tell me", [("<=", 0)]), ("If nobody did, tell me", [("<=", 0)]), ("move them if they are older than 90 days", []), ("If there are 5 or more files", [(">=", 5)]),
    ("Check that there are at least 3 reports, and tell me if some are missing", [(">=", 3), ("else", 0)]), ("There should be 7 files or more. If so, join them. If there are not 7 yet, tell me", [(">=", 7), (">=", 7), ("else", 0)])])
def test_questions_for_a_fork(text, want):
    from flowforge import mend_en
    assert [(q["op"], q["n"]) for q in mend_en.questions(text)] == want


def test_the_answers_stand_behind_their_question(office):
    """The model has turned the question round, and put the move in front of it."""
    text = "If there are more than 4 PDFs in the Inbox, move them to Inbox/PDFs. If there are 4 or fewer, just say \"Not many yet\". Copy Scans/scan0001.pdf to Backup in any case."
    got, _, f = draft(office, text, {"q": "PDFs in the Inbox", "do": "find", "folder": "Inbox", "names": "*.pdf"}, {"q": "move them to Inbox/PDFs", "do": "move", "to": "Inbox/PDFs", "if": "no"}, {"q": "If there are 4 or fewer", "do": "check", "what": "files", "op": "<=", "n": 4}, {"q": 'just say "Not many yet"', "do": "note", "text": "Few.", "if": "yes"})
    assert [d for d, _ in got] == ["find", "check", "move", "note"] and got[1][1]["n"] == 5 and got[3][1]["text"] == "Not many yet" and [s["when"] for s in f["steps"]] == ["ok", "ok", "ok", "else"]


def test_a_condition_on_the_sum_stands_behind_the_sum(office):
    got, _, _ = draft(office, "Add up the Amount per Customer in Sales, forget about anyone who comes to less than £2,500, highest first, save as Big.xlsx", {"q": "Sales", "do": "find", "folder": "Sales", "names": "*"}, {"do": "read"}, {"q": "less than £2,500", "do": "keep", "column": "Amount", "op": "<", "value": "2500"},
                      {"q": "Add up", "do": "sum", "by": ["Customer"], "how": "sum", "columns": ["Amount"]}, {"q": "Big.xlsx", "do": "save", "name": "Big.xlsx"})
    assert [d for d, _ in got] == ["find", "read", "sum", "keep", "sort", "save"] and got[3][1] == {"column": "Amount", "op": ">=", "value": "2500"} and got[4][1]["down"]


def test_the_number_and_the_total_that_were_asked_for_are_told(office):
    got, _, _ = draft(office, "Clear away the scans and tell me how many there were", {"q": "the scans", "do": "find", "folder": "Scans", "names": "*"}, {"q": "Clear away", "do": "trash"}, {"q": "tell me how many there were", "do": "note", "text": "Scans cleared away:"})
    assert got[2] == ("note", {"text": "Scans cleared away: {count}"})
    got, _, _ = draft(office, 'Make a text file in HR called Cover.txt that says "Beth covers for Colin."', {"q": "Make a text file", "do": "note", "text": "Beth covers for Colin.", "file": ""})
    assert got == [("note", {"text": "Beth covers for Colin.", "name": "HR/Cover.txt"})]


def test_a_notice_counts_what_was_packed_or_cleared_away(root):
    for n in range(3):
        put(root, f"s{n}.pdf")
    r = work(root, steps(("find", {"names": "*.pdf"}), ("zip", {"name": "a.zip", "remove": True}), ("note", {"text": "{count}: {list}"})))
    assert r.notes[0]["text"] == "3: s0.pdf\ns1.pdf\ns2.pdf"
    assert work(root, steps(("find", {"names": "*.pdf"}), ("trash",), ("note", {"text": "{count}"}))).notes[0]["text"] == "3"


@pytest.mark.parametrize("text, want", [("call them Delivery note 01.pdf, Delivery note 02.pdf and so on", "Delivery note {nn}"), ("put today's date in front, so 2026-12-14 scan0001.pdf", "{today} {name}"), ("the date of the scan in front, like 2026-12-10 scan0001.pdf", "{file_date} {name}"), ("scan1, scan2 and scan3", "scan{i}")])
def test_new_names_after_an_example(office, text, want):
    got, _, _ = draft(office, f"Rename the files in Scans: {text}", {"q": "the files in Scans", "do": "find", "folder": "Scans", "names": "*"}, {"q": "Rename the files", "do": "rename", "name": "x"})
    assert got[1][1]["name"] == want


def test_every_other_friday_is_not_every_friday(office):
    got, r, f = draft(office, "Every other Friday at 2pm copy the scans to Backup", {"q": "copy the scans", "do": "find", "folder": "Scans", "names": "*"}, {"q": "to Backup", "do": "copy", "to": "Backup"}, when={"every": "week", "days": ["fri"], "time": "14:00"})
    assert f["schedule"] == "" and r["cannot"] == ["Every other Friday"] and [d for d, _ in got] == ["find", "copy"]


def test_a_time_that_is_not_quite_clear_is_pointed_out(office):
    step = {"q": "Scans", "do": "find", "folder": "Scans", "names": "*"}
    _, r, f = draft(office, "Every weekday, look into Scans", step)
    assert f["schedule"] == "0 9 * * 1-5" and r["odd"] == [{"code": "time"}]
    _, r, f = draft(office, "Every day at 8:30 and 17:00, look into Scans", step)
    assert f["schedule"] == "30 8 * * *" and r["odd"] == [{"code": "schedule"}]
    _, r, f = draft(office, "Twice a day, at 9 and at 4, look into Scans", step)
    assert f["schedule"] == "0 9,16 * * *" and not r["odd"]


def test_the_prompt_goes_by_the_language_of_the_request(root):
    asked = []

    class Gateway:
        def run(self, messages, *a, **k):
            asked.append((messages, k["schema"]))
            yield {"type": "delta", "text": json.dumps({"steps": [], "cannot": []})}
    for text, screen in (("Move the PDFs in 受信 to Done please", "ja"), ("PDFを Done に移して", "en"), ("把PDF移到Done", "en")):
        list(ai.Draft(type("Core", (), {"gateway": Gateway()})).stream(text, Space(root), NOW.date(), screen))
    said = ["".join(m["content"] for m in messages[:-1]) for messages, _ in asked[::2]]
    assert "British English" in said[0] and not re.search(r"[\u3040-\u9fff]", said[0].replace("件数", "")) and "日本語" in said[1] and "中文" in said[2]
    assert "bigger_mb" in json.dumps(asked[0][1]) and "bigger_mb" not in json.dumps(asked[2][1])


# ---------------------------------------------------------------- words -> flow, in Japanese and Chinese
KNOWN = {"folders": ["受信", "売上"], "heads": {"売上/a.csv": ["日付", "支店", "金額（円）"]}, "files": [], "day": tokens.of_day(NOW.date())}


def said(*items, text="", when=None, cannot=()):
    return ai.shape({"name": "n", "when": when or {"every": "none"}, "steps": list(items), "cannot": list(cannot)}, text, KNOWN, "ja")


def test_every_step_shows_the_words_it_came_from():
    text = "受信フォルダーのPDFを「整理」に移して。古い順に並べてほしい気持ちもあります。Slackにも送って"
    f, r = said({"q": "受信フォルダーのPDFを", "do": "find", "if": "always", "folder": "受信フォルダー", "names": "*.pdf", "age": "any", "age_n": 0}, {"q": "「整理」に移して", "do": "move", "if": "always", "to": "整理"}, {"q": "全部消して", "do": "trash", "if": "always"}, {"q": "", "do": "format_disk"}, text=text, cannot=["Slackにも送って"])
    assert [s["do"] for s in f["steps"]] == ["find", "move"] and r["guessed"] == []          # "delete everything" was the idea of the model
    assert r["cannot"] == ["Slackにも送って"] and r["open"] == ["古い順に並べてほしい気持ちもあります"]


def test_the_draft_is_set_right_by_rules():
    f, r = said({"q": "売上", "do": "find", "if": "always", "folder": "", "names": "売上/*.csv"}, {"q": "合計", "do": "sum", "if": "always", "by": ["支店"], "how": "sum", "columns": ["金額"]}, {"q": "1000", "do": "check", "if": "always", "what": "total", "column": "金額", "op": ">=", "n": 1000},
                {"q": "保存", "do": "save", "if": "yes", "name": "集計", "one_file_per": ""}, {"q": "知らせ", "do": "note", "if": "no", "text": "少ない"}, {"q": "最後に知らせ", "do": "note", "if": "always", "text": "終わり"}, text="売上を合計、1000以上なら保存、違えば知らせ、最後に知らせ", when={"every": "week", "days": ["mon", "fri"], "time": "8:30"})
    assert [(s["do"], s["after"], s["when"]) for s in f["steps"]] == [("find", [], "ok"), ("read", ["s1"], "ok"), ("sum", ["s2"], "ok"), ("check", ["s3"], "ok"), ("save", ["s4"], "ok"), ("note", ["s4"], "else"), ("note", ["s5", "s6"], "ok")]
    assert f["steps"][0]["set"]["folder"] == "売上" and f["steps"][2]["set"]["columns"] == ["金額（円）"] and f["steps"][4]["set"]["name"] == "集計.xlsx" and f["schedule"] == "30 8 * * 1,5" and not flow.problems(f)


def test_what_the_model_learns_about_the_folder(root):
    put(root, "Sales/a.csv", "Branch,Amount\nDunmere,a secret value\n")
    put(root, "memo.txt", "a secret text")
    text, known = ai.look(Space(root))
    assert "a.csv [Branch, Amount]" in text and "secret" not in text and "Dunmere" not in text and known["folders"] == ["Sales"]


# ---------------------------------------------------------------- the web side
@pytest.fixture
def client(home):
    from flowforge.app import create_app
    app = create_app(autostart=False)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        yield c


def events(response):
    return [json.loads(x) for x in response.text.splitlines()]


def test_from_words_to_a_run_with_the_stand_in_model(home, model):
    from flowforge.app import create_app
    model()
    app = create_app(autostart=False)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        app.state.core.runtime.start("qwen3.5-2b")
        d = c.get("/api/home").json()
        folder = d["folders"][0]
        got = events(c.post("/api/draft", json={"text": "Move the PDFs in Inbox. Tell the others on Slack", "folder": folder["id"]}))
        assert [e["do"] for e in got if e["type"] == "step"] == ["find", "move"]
        result = got[-1]
        assert result["type"] == "result" and result["problems"] == [] and result["remarks"]["cannot"] == ["Tell the others on Slack"] and result["place"] == "local"
        fid = c.post("/api/flows", json={"flow": result["flow"], "folder": folder["id"]}).json()["id"]
        assert c.post(f"/api/flows/{fid}/preview").status_code == 409
        assert c.post(f"/api/flows/{fid}/rehearse").json()["ok"]
        r = c.post(f"/api/flows/{fid}/preview").json()
        assert c.post(f"/api/runs/{r['id']}/approve", json={"digest": r["digest"]}).json()["state"] == "done"
        row = lambda: c.get("/core/savings").json()["minutes"]          # noqa: E731
        assert row() == 15
        assert c.post(f"/api/runs/{r['id']}/undo").json()["state"] == "undone" and row() == 0
        app.state.core.runtime.stop()


def test_a_model_that_makes_things_up_does_no_harm(home, model, monkeypatch):
    from flowforge.app import create_app
    monkeypatch.setenv("FAKE_LLAMA", "wrong")
    model()
    app = create_app(autostart=False)
    with TestClient(app, base_url="http://127.0.0.1") as c:
        app.state.core.runtime.start("qwen3.5-2b")
        folder = c.get("/api/home").json()["folders"][0]
        got = events(c.post("/api/draft", json={"text": "Move the PDFs in Inbox", "folder": folder["id"]}))[-1]
        assert [s["do"] for s in got["flow"]["steps"]] == ["find", "move"] and got["remarks"]["guessed"] == []
        app.state.core.runtime.stop()


def test_without_ai(client):
    folder = client.get("/api/home?lang=en").json()["folders"][0]
    got = events(client.post("/api/draft", json={"text": "Move the PDFs please", "folder": folder["id"], "lang": "en"}))
    assert got[-1]["type"] == "error" and got[-1]["code"] in ("no_model", "engine_none")
    assert client.post("/api/near", json={"text": "Move the PDFs by month please", "lang": "en"}).json()[0]["name"] == "month_folders"
    assert len(client.get("/api/templates?lang=en").json()) == 8


def test_bad_requests(client):
    folder = client.get("/api/home").json()["folders"][0]["id"]
    for path, body in (("/api/flows", {"flow": {"steps": [{"do": "shell"}]}, "folder": folder}), ("/api/flows", {"flow": {"steps": []}, "folder": 999}), ("/api/folders", {"path": "/"}), ("/api/draft", {"text": "x" * 3000, "folder": folder}), ("/api/runs/1/approve", {"digest": "x"}), ("/api/schedule", {"every": "week", "time": "25:00"})):
        assert client.post(path, json=body).status_code in (400, 403, 404, 422), path
    assert client.get("/api/flows/999").status_code == 404 and client.get("/api/browse?path=/no/such").status_code == 400
    assert client.get("/api/home", headers={"Host": "evil.example"}).status_code == 403


def test_samples_can_go_and_come_back(client):
    assert len(client.get("/api/home?lang=ja").json()["flows"]) == 3
    client.delete("/api/samples?lang=ja")
    assert client.get("/api/home?lang=ja").json()["flows"] == [] == client.get("/api/home?lang=ja").json()["folders"]
    client.post("/api/samples?lang=ja")
    assert len(client.get("/api/home?lang=ja").json()["flows"]) == 3 and len(client.get("/api/home?lang=zh").json()["flows"]) == 3


# ---------------------------------------------------------------- languages
def test_languages_have_the_same_texts():
    texts = {p.stem: json.loads(p.read_text(encoding="utf-8")) for p in (HERE / "locales").glob("*.json")}
    assert set(texts) >= {"ja", "zh", "en"}
    for lang, t in texts.items():
        assert t.keys() == texts["ja"].keys(), (lang, t.keys() ^ texts["ja"].keys())
        for k, v in t.items():
            assert v.strip() and sorted(re.findall(r"\{[\w:]+\}", v)) == sorted(re.findall(r"\{[\w:]+\}", texts["ja"][k])), (lang, k)
        if lang == "en":
            assert not [k for k, v in t.items() if re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", v)]
        if lang == "zh":
            assert not [k for k, v in t.items() if re.search(r"[\u3041-\u3096\u30a1-\u30fa]", v)]
    core = json.loads((Path(ai.AIError.__module__ and __import__("ai_core").__file__).parent / "locales/ja.json").read_text(encoding="utf-8"))
    have = texts["ja"].keys() | core.keys()
    code = "".join(p.read_text(encoding="utf-8") for p in HERE.glob("*.py"))
    for name in set(re.findall(r'AIError\("(\w+)"', code)):
        assert f"error.{name}" in have, name
    for name in set(re.findall(r'\bbad\("(\w+)"', code)) | {"odd_value", "no_steps", "flow_circle", "outside", "bad_name", "name_missing"}:
        assert f"problem.{name}" in have, name
    for do, fields in flow.SPEC.items():
        assert {f"do.{do}", f"do.{do}_help"} <= have
        for k, v in fields.items():
            assert f"field.{do}.{k}" in have or f"field.{k}" in have, (do, k)
            for c in v[2] if v[0] == "choice" else ():
                assert f"choice.{k}.{c}" in have, (k, c)


def test_no_text_is_written_into_the_screens():
    for f in (HERE / "static").glob("*.*"):
        if f.suffix in (".js", ".html"):
            code = re.sub(r"//.*", "", f.read_text(encoding="utf-8"))
            assert not re.search(r"[\u3040-\u30ff\u4e00-\u9fff]", code), f.name
            keys = json.loads((HERE / "locales/ja.json").read_text(encoding="utf-8")).keys() | json.loads((Path(__import__("ai_core").__file__).parent / "locales/ja.json").read_text(encoding="utf-8")).keys()
            assert not [k for k in re.findall(r'\bt\("([\w.]+)"', code) if k not in keys]


def test_a_new_language_needs_one_file(tmp_path, monkeypatch, root):
    other = tmp_path / "locales"
    shutil.copytree(HERE / "locales", other)
    (other / "fr.json").write_text((HERE / "locales/en.json").read_text(encoding="utf-8").replace('"English"', '"Français"').replace('"Total"', '"Somme"'), encoding="utf-8")
    monkeypatch.setattr(words, "LOCALES", other)
    words._bundle.cache_clear()
    try:
        assert words.known("fr") == "fr" and words.of("fr")("data.total") == "Somme"
        samples.fill(root / "s", NOW)
        assert engine.Run(samples.template("sales_sum", "fr"), Space(root / "s"), NOW, "fr").work().state == "ready"
    finally:
        words._bundle.cache_clear()


def test_overlay_never_writes(root):
    put(root, "a.txt")
    o, before = Overlay(Space(root), NOW), state(root)
    n = o.scan("", False)[0]
    moved = o.move("s", n, "b/c.txt", "number")
    o.write("s", "b/d.txt", b"x", "number")
    o.trash("s", moved)
    assert state(root) == before and [d["do"] for d in o.deeds] == ["move", "write", "trash"] and not o.exists("b/c.txt") and o.exists("B/D.TXT")


def test_names_after_an_example_and_dates_that_stay_alive(root):
    put(root, "Scans/scan_a.pdf")
    put(root, "Scans/ut.pdf")
    known = {"folders": ["Scans"], "heads": {}, "files": Space(root).scan("", True), "day": tokens.of_day(NOW.date())}
    text = "Put today's date in front of every PDF in Scans (like 20261214_scan_a.pdf), write list_2026-12-14.txt"
    f, _ = ai.shape({"steps": [{"q": "PDF in Scans", "do": "find", "folder": "Scans", "names": "*.pdf"}, {"q": "today's date in front", "do": "rename", "name": "date"}, {"q": "write list", "do": "note", "text": "x", "file": "list_2026-12-14"}]}, text, known, "en")
    assert f["steps"][1]["set"]["name"] == "{yyyymmdd}_{name}" and f["steps"][2]["set"]["name"] == "list_{today}"


def test_nothing_is_deleted_that_the_words_do_not_ask_for():
    text = "受信のPDFを控えにコピーして。元は残す。pngはいらない"
    f, _ = said({"q": "受信のPDF", "do": "find", "folder": "受信", "names": "*.pdf"}, {"q": "控えにコピーして。元は残す", "do": "move", "to": "控え"}, {"q": "pngはいらない", "do": "trash"}, text=text)
    assert [s["do"] for s in f["steps"]] == ["find", "copy"]
    f, _ = said({"q": "受信のPDF", "do": "find", "folder": "受信", "names": "*.pdf"}, {"q": "まとめて", "do": "zip", "name": "a.zip", "remove_originals": True}, {"do": "trash"}, text="受信のPDFを a.zip にまとめて")
    assert [(s["do"], s["set"].get("remove")) for s in f["steps"]] == [("find", None), ("zip", False)]


def test_the_same_table_has_the_same_fingerprint_later(root, monkeypatch):
    """Excel files carry the second in which they were made."""
    put(root, "a.csv", "Branch,Amount\nDunmere,5\nWexcliffe,7\n")
    f = steps(("find", {"names": "a.csv"}), ("read",), ("save", {"name": "b.xlsx"}))
    real, sizes, seen = table.to_bytes, iter((0, 1, 5)), set()
    monkeypatch.setattr(table, "to_bytes", lambda *a: real(*a) + b"\0" * next(sizes))
    for _ in range(3):
        seen.add(work(root, f).digest())
    assert len(seen) == 1


def test_after_saving_the_originals_go_on(root):
    """"Add it up, save it, and put the CSV into Done": the files that were read are meant, not the new one."""
    put(root, "a.csv", "Branch,Amount\nDunmere,5\n")
    r = work(root, steps(("find", {"names": "a.csv"}), ("read",), ("save", {"name": "b.xlsx"}), ("move", {"to": "done"}), ("note", {"text": "{made}|{list}"})))
    assert [(d["do"], d["from"], d["to"]) for d in r.deeds] == [("write", "", "b.xlsx"), ("move", "a.csv", "done/a.csv")] and r.notes[0]["text"] == "b.xlsx|a.csv"


@pytest.mark.parametrize("text, heads, by, column", [
    ("支店ごとに金額を合計し、保存して", ["日付", "支店", "金額"], "支店", "金額"), ("按“门店”合计金额，保存", ["日期", "门店", "金额"], "门店", "金额"), ("Join them, total the Amount per Shop and save it", ["Date", "Shop", "Amount"], "Shop", "Amount"), ("まとめて保存して", ["支店", "金額"], None, None)])
def test_a_sum_that_the_model_passed_over(text, heads, by, column):
    known = KNOWN | {"heads": {"a.csv": heads}}
    f, r = ai.shape({"steps": [{"q": text[:3], "do": "find", "names": "a.csv"}, {"do": "read"}, {"do": "save", "name": "b.xlsx"}]}, text, known, "ja")
    sums = [s["set"] for s in f["steps"] if s["do"] == "sum"]
    assert [(s["by"], s["columns"]) for s in sums] == ([([by], [column])] if by else []) and not r["guessed"][1:]


def test_a_wish_without_a_step_is_named():
    _, r = said({"q": "売上のCSVを", "do": "find", "folder": "売上", "names": "*.csv"}, {"q": "別に移して", "do": "move", "to": "別"}, text="売上のCSVを、金額の大きい順に並べて、別に移して")
    assert r["open"] == ["金額の大きい順に並べて"]


@pytest.mark.parametrize("text, plan", [
    ("毎週月曜の8時半に、在庫を見て", "30 8 * * 1"), ("月末の18時に、日報を", "0 18 L * *"), ("毎月1日の朝9時に", "0 9 1 * *"), ("平日の10時に", "0 10 * * 1-5"), ("毎日18時に", "0 18 * * *"), ("毎週月・水・金の夕方5時", "0 17 * * 1,3,5"), ("毎週火曜と木曜、朝7:45に", "45 7 * * 2,4"),
    ("毎朝、受信フォルダーを", "0 9 * * *"), ("毎月25日の午後1時15分に", "15 13 25 * *"), ("毎月末に集計", "0 9 L * *"), ("金曜の夜8時に", "0 20 * * 5"), ("毎週日曜の夕方5時にやってほしいこと", "0 17 * * 0"),
    ("每周一早上8点半", "30 8 * * 1"), ("每月最后一天18点，把", "0 18 L * *"), ("每月1日早上9点", "0 9 1 * *"), ("工作日10点，检查", "0 10 * * 1-5"), ("每天下午三点", "0 15 * * *"), ("每周二、周四晚上八点半", "30 20 * * 2,4"), ("每月15号中午12点", "0 12 15 * *"), ("每周一到周五9:15", "15 9 * * 1-5"),
    ("Every Monday at 8:30, look", "30 8 * * 1"), ("On the last day of the month at 18:00", "0 18 L * *"), ("On the 1st of every month at 9:00", "0 9 1 * *"), ("On weekdays at 10:00", "0 10 * * 1-5"), ("Every day at 18:00", "0 18 * * *"), ("every Tuesday and Friday at 5pm", "0 17 * * 2,5"), ("at 7 in the evening every day", "0 19 * * *"), ("every day at 23:45 pls", "45 23 * * *"), ("daily at noon", "0 12 * * *"),
    ("売上の表をまとめて。手動でいい", ""), ("90日より古いファイルを移して", None), ("月末在庫.xlsx を読んで", None), ("move the files from Monday", None), ("隔週月曜に", None), ("3時間分のログ", None), ("日曜日の売上を合計して", None)])
def test_when_in_words(text, plan):
    from flowforge.say_when import when
    got = when(text)
    assert (None if got is None else cron.build(got)) == plan


def test_the_examples_say_when_their_flow_runs():
    for lang in ("ja", "zh", "en"):
        for name in samples.TEMPLATES:
            from flowforge.say_when import when
            t = samples.template(name, lang)
            assert cron.build(when(t["say"]) or {}) == t["schedule"], (lang, name)


@pytest.mark.parametrize("text, heads, want", [
    ("在庫数が発注点より少ない品物を", ["在庫数", "発注点"], ("在庫数", "<", "[発注点]")), ("找出库存数低于订货点的品名", ["库存数", "订货点"], ("库存数", "<", "[订货点]")), ("items where In stock is below Reorder at.", ["In stock", "Reorder at"], ("In stock", "<", "[Reorder at]")),
    ("残業が45以上の人", ["氏名", "残業"], ("残業", ">=", "45")), ("金額が1,000円を超えるもの", ["金額"], ("金額", ">", "1000")), ("金额不超过500的", ["金额"], ("金额", "<=", "500")), ("在庫数を合計して", ["在庫数", "発注点"], None)])
def test_a_condition_that_the_model_passed_over(text, heads, want):
    got = mend.conditions(text, {"heads": {"a": heads}})
    assert [(g["column"], g["op"], g["value"]) for g in got] == ([want] if want else [])


def test_a_condition_that_the_model_turned_round():
    known = KNOWN | {"heads": {"a.csv": ["库存数", "订货点"]}}
    f, _ = ai.shape({"steps": [{"do": "find", "names": "a.csv"}, {"do": "read"}, {"do": "keep", "column": "订货点", "op": "<", "value": "[库存数]"}, {"do": "save", "name": "b.csv"}]}, "找出库存数低于订货点的品名，保存", known, "zh")
    assert [(s["set"]["column"], s["set"]["op"], s["set"]["value"]) for s in f["steps"] if s["do"] == "keep"] == [("库存数", "<", "[订货点]")]


@pytest.mark.parametrize("name, text, files, want", [
    ("已整理", "移到“已整理/年-月”文件夹", True, "已整理/{file_month}"), ("整理済み/年-月", "", True, "整理済み/{file_month}"), ("Copies", "to \"Copies/today's date\".", True, "Copies/{today}"), ("Sorted/year-month", "", True, "Sorted/{file_month}"),
    ("スキャン_日付_番号", "", True, "スキャン_{file_date}_{n}"), ("売上集計_先月の年月.xlsx", "", False, "売上集計_{last_yyyymm}.xlsx"), ("Scan_date_number", "", True, "Scan_{file_date}_{n}"), ("updates", "", True, "updates"), ("控え/{today}", "", True, "控え/{today}")])
def test_words_that_stand_for_a_date(name, text, files, want):
    assert mend.spoken(name, text, files) == want


def test_names_from_a_mac_and_names_with_spaces(root, tmp_path):
    import unicodedata
    names = [unicodedata.normalize("NFD", "Café/Menü.pdf"), "Inbox/ two  words .pdf", unicodedata.normalize("NFD", "ばら/プラン.pdf")]
    for n in names:
        put(root, n, n)
    before, r = state(root), work(root, steps(("find", {"deep": True, "names": "*.pdf"}), ("move", {"to": "Façade"})))
    assert [d["to"] for d in r.deeds] == ["Façade/Menü.pdf", "Façade/two  words .pdf", "Façade/プラン.pdf"]
    apply.run(Space(root), r, tmp_path / "j")
    assert len(rehearse.tree(root / "Façade")) == 3
    assert apply.take_back(root, apply.Journal(tmp_path / "j")) == [] and state(root) == before


def test_what_is_moved_is_found_first():
    f, _ = said({"q": "PDFを整理に移して", "do": "move", "to": "整理"}, {"q": "受信のPDF", "do": "find", "folder": "受信", "names": "*.pdf"}, text="受信のPDFを整理に移して")
    assert [(s["do"], s["after"]) for s in f["steps"]] == [("find", []), ("move", ["s1"])] and not flow.problems(f)


def test_a_draft_that_stops_halfway_is_tried_again(root):
    put(root, "a.csv", "支店,金額\n東,5\n")
    text, first = "a.csv を読んで、支店ごとに金額を合計して b.xlsx に保存して。a.csv は c.zip にして", {"q": "a.csv", "do": "find", "names": "a.csv"}
    replies = [{"steps": [first, {"do": "read"}], "cannot": []}, {"steps": [first, {"do": "read"}, {"q": "b.xlsx に保存", "do": "save", "name": "b.xlsx"}, {**first}, {"q": "c.zip にして", "do": "zip", "name": "c.zip"}], "cannot": []}]

    class Gateway:
        calls = 0

        def run(self, *a, **k):
            Gateway.calls += 1
            yield {"type": "delta", "text": json.dumps(replies[Gateway.calls - 1])}
    events = list(ai.Draft(type("Core", (), {"gateway": Gateway()})).stream(text, Space(root), NOW.date()))
    assert Gateway.calls == 2 and [e["type"] for e in events if e["type"] != "step"] == ["again", "result"]
    assert [s["do"] for s in events[-1]["flow"]["steps"]] == ["find", "read", "sum", "save", "find", "zip"]


@pytest.mark.parametrize("late", [False, True], ids=["before the file changed", "after it"])
@pytest.mark.parametrize("do", ["write", "copy", "zip", "replace", "move"])
def test_a_file_that_somebody_puts_there_after_the_power_cut_is_never_deleted(root, tmp_path, do, late):
    put(root, "a.csv", "Branch,Amount\nDunmere,5\n")
    f = {"write": steps(("find", {"names": "a.csv"}), ("read",), ("save", {"name": "x/new.csv"})), "copy": steps(("find", {"names": "a.csv"}), ("copy", {"to": "x", "name": "new"})), "zip": steps(("find", {"names": "a.csv"}), ("zip", {"name": "x/new.zip"})),
         "replace": steps(("find", {"names": "a.csv"}), ("read",), ("save", {"name": "x/new.csv", "clash": "replace"})), "move": steps(("find", {"names": "a.csv"}), ("move", {"to": "x", "name": "new"}))}[do]
    if do == "replace":
        put(root, "x/new.csv", "the old one")
    r = work(root, f)
    with pytest.raises(KeyboardInterrupt):
        apply.run(Space(root), r, tmp_path / "j", stop_after=0, late=late)
    theirs = put(root, r.deeds[0]["to"], "written by a person before the next start")
    left = apply.recover(tmp_path / "j")
    assert theirs.read_text() == "written by a person before the next start" and (root / "a.csv").read_text(encoding="utf-8") == "Branch,Amount\nDunmere,5\n"
    if late or do == "replace":          # something of ours was lost under it: said, with the place of the copy where there is one
        assert [x["code"] for x in left] == ["changed_since"] and (do != "replace" or Path(left[0]["kept"]).read_text() == "the old one")


def test_the_rules_make_nothing_twice():
    """「売上集計_先月の年月.xlsx」 is the table that is saved already."""
    text = "売上フォルダーの表を1つにまとめて、支店ごとに金額（円）を合計し、「売上集計_先月の年月.xlsx」で保存して"
    f, _ = said({"q": "売上フォルダー", "do": "find", "folder": "売上", "names": "*.csv"}, {"do": "read"}, {"q": "で保存して", "do": "save", "name": "売上集計_{last_yyyymm}.xlsx"}, text=text)
    assert [s["do"] for s in f["steps"]] == ["find", "read", "sum", "save"] and f["steps"][2]["set"]["columns"] == ["金額（円）"]


def test_a_notice_in_a_mail_file_is_a_draft_mail():
    f, _ = said({"q": "look in Sales", "do": "find", "folder": "Sales", "names": "*.csv"}, {"q": "draft an order mail", "do": "note", "text": "{count} items to order.", "file": "order.eml"}, text="look in Sales and draft an order mail")
    assert [(s["do"], s["set"].get("name")) for s in f["steps"]][-1] == ("mail", "order.eml") and f["steps"][-1]["set"]["text"].startswith("{count} items")


@pytest.mark.parametrize("name, known", [("dev", {"d08"}), ("test", set()), ("test2", {"u12", "u16"})])
def test_the_rules_still_set_the_same_drafts_right(name, known):
    """What a real model once wrote for the requests in cases/, without the model. These drafts were seen while the rules were made: this guards the rules, it is no measure of them."""
    folder = Path(__file__).parent
    sys.path.insert(0, str(folder.parent / "scripts"))
    import quality
    cases = {c["id"]: c for c in json.loads((folder / f"cases/{name}.json").read_text("utf-8"))}
    wrong = set()
    for cid, raw in json.loads((folder / "cases/replies.json").read_text("utf-8"))[name].items():
        class Said:
            def make(self, say, space, day, lang, raw=raw):
                _, there = ai.look(space)
                flow, remarks = ai.shape(raw, say, there | {"day": tokens.of_day(day)}, lang)
                return {"flow": flow, "remarks": remarks}
        if quality.one(cases[cid], Said())["wrong"]:
            wrong.add(cid)
    assert wrong == known


def test_a_table_is_looked_for_and_not_the_one_to_be_made(office):
    """The model opens the file that the request wants to have written."""
    got, _, _ = draft(office, "List the invoices due in October in Finance/Due October.xlsx, oldest first", {"q": "Finance/Due October.xlsx", "do": "find", "folder": "Finance", "names": "Due October.xlsx"}, {"q": "List the invoices due in October", "do": "read"},
                      {"q": "oldest first", "do": "sort", "column": "Due", "order": "small_first"}, {"q": "save the table", "do": "save", "name": "Invoices due in October.csv"})
    assert [d for d, _ in got] == ["find", "read", "keep", "sort", "save"] and got[0][1]["names"] == "Unpaid invoices.csv" and got[2][1]["value"] == "2026-10" and got[4][1]["name"] == "Finance/Due October.xlsx"


def test_a_word_that_only_some_of_the_names_have_narrows_the_choice(office):
    got, _, _ = draft(office, "Copy the lease (the final version) to HR and call it Lease Dunmere 2026.pdf", {"q": "the lease (the final version)", "do": "find", "folder": "Contracts", "names": "Lease Dunmere*.pdf"}, {"q": "Copy the lease (the final version) to HR", "do": "copy", "to": "HR", "new_name": "Lease Dunmere 2026.pdf"})
    assert got[0][1]["names"] == "Lease Dunmere*final*.pdf" and got[1][1] == {"to": "HR", "name": "Lease Dunmere 2026.pdf"}


def test_a_list_with_a_total_below_it_is_no_sum(office, tmp_path):
    text = "The sales over £500, by date, with date, customer and amount only, in Reports/Large sales.xlsx, and add a total at the end"
    got, r, f = draft(office, text, {"q": "The sales over £500", "do": "find", "folder": "Sales", "names": "*"}, {"do": "read"}, {"q": "The sales over £500", "do": "keep", "column": "Amount", "op": ">=", "value": "500"},
                      {"q": "add a total at the end", "do": "sum", "by": ["Date", "Customer"], "how": "sum", "columns": ["Amount"], "label": "Total"}, {"q": "Reports/Large sales.xlsx", "do": "save", "name": "Reports/Large sales.xlsx"})
    assert [d for d, _ in got] == ["find", "read", "keep", "sort", "save"] and got[4][1]["total"] and got[4][1]["columns"] == ["Date", "Customer", "Amount"] and got[2][1]["op"] == ">" and not r["open"]
    samples.fill(tmp_path / "s", NOW)
    apply.run(Space(tmp_path / "s"), engine.Run(f, Space(tmp_path / "s"), NOW, "en").work(), tmp_path / "j")
    rows = list(openpyxl.load_workbook(tmp_path / "s/Reports/Large sales.xlsx").active.values)
    assert rows[0] == ("Date", "Customer", "Amount") and rows[-1][0] == "Total" and round(rows[-1][2], 2) == round(sum(r[2] for r in rows[1:-1]), 2) and len(rows) == 15


def test_each_move_belongs_to_its_own_choice(office):
    text = "Tidy the Inbox: everything that is not an invoice goes to Inbox/Other, the invoices go to Finance/Invoices"
    got, _, f = draft(office, text, {"q": "everything that is not an invoice", "do": "find", "folder": "Inbox", "names": "Invoice*.pdf"}, {"q": "the invoices", "do": "find", "folder": "Inbox", "names": "Invoice*.pdf"},
                      {"q": "everything that is not an invoice goes to Inbox/Other", "do": "move", "to": "Inbox/Other"}, {"q": "the invoices go to Finance/Invoices", "do": "move", "to": "Finance/Invoices"})
    assert [(d, s.get("names") or s.get("to")) for d, s in got] == [("find", "*;!*invoice*"), ("move", "Inbox/Other"), ("find", "Invoice*.pdf"), ("move", "Finance/Invoices")] and f["steps"][3]["after"] == ["s3"]


@pytest.mark.parametrize("text, name, want", [("rename the scans so they start with \"GRN \"", "scan0001.pdf;scan0002.pdf", "GRN {name}"), ("add the date in front of the names", "", "{file_date} {name}"), ("put today's date at the end of each name", "", "{name} {today}"), ("rename it Prices.xlsx", "Prices.xlsx", ""), ("rename them to Scan_date_number", "", "Scan_date_number")])
def test_new_names_in_the_words_of_the_person(text, name, want):
    from flowforge import mend_en
    assert mend_en.new_name(text, name) == want


@pytest.mark.parametrize("text, line", [("on the 1st and 15th of the month at 9", "0 9 1,15 * *"), ("On the 10th and the 25th of each month at 11 in the morning", "0 11 10,25 * *"), ("every month on the 5th, 15th and 25th at 8am", "0 8 5,15,25 * *"), ("on the first and the last day of each month", "0 9 1,L * *"), ("on the 1st at 8, please", "0 8 1 * *")])
def test_several_days_of_a_month(text, line):
    assert cron.build(say_when.when(text)) == line and cron.build(cron.simple(line)) == line and cron.simple(line)["every"] == "month"


def test_days_that_belong_to_a_thing_are_no_time():
    assert say_when.when("There should be one for every working day") is None and say_when.when("one report per working day") is None and say_when.beyond("Every quarter hour check the scans") == ["Every quarter hour"]


def test_steps_come_into_the_only_sensible_order(office):
    got, _, _ = draft(office, "which items are below their reorder level? put them in Stock/Low.csv sorted by supplier", {"q": "which items are below their reorder level", "do": "find", "folder": "Stock", "names": "Stock list.xlsx"}, {"do": "read"},
                      {"q": "below their reorder level", "do": "keep", "column": "In stock", "op": "<", "value": "[Reorder level]"}, {"q": "Stock/Low.csv", "do": "save", "name": "Stock/Low.csv"}, {"q": "sorted by supplier", "do": "sort", "column": "Supplier", "order": "small_first"})
    assert [d for d, _ in got] == ["find", "read", "keep", "sort", "save"]


def test_a_request_to_send_becomes_a_draft_and_says_so(office):
    got, r, _ = draft(office, "Send Owen the sales total for November every Monday at 8", {"q": "sales", "do": "find", "folder": "Sales", "names": "Sales_*"}, {"q": "Send Owen the sales total", "do": "note", "text": "Sales total for November: {sum:Amount}.", "file": "total.eml"})
    assert [d for d, _ in got] == ["find", "read", "mail"] and r["cannot"]


def test_old_copies_go_and_never_the_originals(office, tmp_path):
    """The model throws away what it has just copied. On the first day the folder for the copies is not even there."""
    text = "At 10pm every night copy the whole Contracts folder to Backup/Contracts, delete copies there which are older than 30 days"
    got, _, f = draft(office, text, {"q": "copy the whole Contracts folder to Backup/Contracts", "do": "copy", "to": "Backup/Contracts"}, {"q": "delete copies there which are older than 30 days", "do": "trash"})
    assert [(d, s.get("folder") or s.get("to")) for d, s in got] == [("find", "Backup/Contracts"), ("trash", None), ("find", "Contracts"), ("copy", "Backup/Contracts")] and got[0][1]["older"] == 30 and "older" not in got[2][1]
    samples.fill(tmp_path / "s", NOW)
    r = engine.Run(f, Space(tmp_path / "s"), NOW, "en").work()
    assert not r.error and {d["do"] for d in r.deeds} == {"copy"} and len(r.deeds) == 8


def test_one_order_for_several_folders(office):
    trash = {"q": "Remove everything", "do": "trash"}
    got, _, _ = draft(office, "Remove everything older than half a year from Daily reports and Scans", {"q": "older than half a year from Daily reports and Scans", "do": "find", "names": "Daily reports/*.txt;Scans/*.pdf", "age": "older", "age_n": 6, "age_unit": "month"}, trash)
    assert [(d, s.get("folder"), s.get("older")) for d, s in got] == [("find", "Daily reports", 6), ("trash", None, None), ("find", "Scans", 6), ("trash", None, None)]
    got, _, _ = draft(office, "Back up Finance and HR to Backup", {"q": "Back up Finance and HR", "do": "copy", "to": "Backup"}, {"q": "Finance", "do": "find", "folder": "Finance", "names": "*"}, {"q": "HR", "do": "find", "folder": "HR", "names": "*"})
    assert [(d, s.get("folder")) for d, s in got] == [("find", "Finance"), ("copy", None), ("find", "HR"), ("copy", None)]
    _, _, f = draft(office, "Zip Finance and HR as Backup/Both.zip", {"q": "Finance", "do": "find", "folder": "Finance", "names": "*"}, {"q": "HR", "do": "find", "folder": "HR", "names": "*"}, {"q": "Zip Finance and HR as Backup/Both.zip", "do": "zip", "name": "Backup/Both.zip"})
    assert f["steps"][-1]["do"] == "zip" and f["steps"][-1]["after"] == ["s1", "s2"]


def test_words_in_quotes_are_no_question(office):
    text = 'if the number of files in Scans is 5 or higher zip them up as Archive/Scans.zip and bin them, if not leave a message that says "Not enough scans yet"'
    got, _, f = draft(office, text, {"q": "if the number of files in Scans is 5 or higher", "do": "check", "what": "files", "op": ">=", "n": 5}, {"q": "zip them up as Archive/Scans.zip", "do": "zip", "if": "yes", "name": "Archive/Scans.zip"}, {"q": "bin them", "do": "trash", "if": "yes"},
                      {"q": 'leave a message that says "Not enough scans yet"', "do": "note", "if": "no", "text": "Not enough scans yet"})
    assert [d for d, _ in got] == ["find", "check", "zip", "note"] and f["steps"][1]["set"]["op"] == ">=" and got[1][1]["n"] == 5 and got[2][1]["remove"] and f["steps"][3]["when"] == "else"


def test_not_marked_as_is_the_opposite(office):
    got, _, _ = draft(office, "Show the invoices that are more than £1,000 and still not marked as Disputed, in Finance/Chase.xlsx", {"q": "the invoices", "do": "find", "folder": "Finance", "names": "Unpaid invoices.csv"}, {"do": "read"}, {"q": "Finance/Chase.xlsx", "do": "save", "name": "Finance/Chase.xlsx"})
    assert [(s["column"], s["op"], s["value"]) for d, s in got if d == "keep"] == [("Amount", ">", "1000"), ("Status", "!=", "Disputed")]


def test_the_month_moves_on_with_the_calendar(office):
    got, _, _ = draft(office, "Move the reports from last month to Archive/Reports", {"q": "Move the reports from last month to Archive/Reports", "do": "find", "folder": "Daily reports", "names": "*.txt", "age": "older", "age_n": 1, "age_unit": "month"}, {"q": "Move the reports", "do": "move", "to": "Archive/Reports"})
    assert got[0] == ("find", {"folder": "Daily reports", "names": "Report_{last_month}*.txt"})
    got, _, _ = draft(office, "Copy last month's sales files into Archive", {"q": "last month's sales files", "do": "find", "folder": "Sales", "names": "Sales_*_202611.*"}, {"q": "Copy into Archive", "do": "copy", "to": "Archive"})
    assert got[0][1]["names"] == "Sales_*_{last_yyyymm}.*"


def test_the_total_and_the_number_side_by_side(office, tmp_path):
    text = "For each customer: total amount and number of sales in November, Reports/Customers.xlsx"
    got, _, f = draft(office, text, {"q": "sales in November", "do": "find", "folder": "Sales", "names": "Sales_*"}, {"do": "read"}, {"q": "total amount", "do": "sum", "by": ["Customer"], "how": "sum", "columns": ["Amount"], "label": "Total Amount"}, {"q": "number of sales", "do": "sum", "by": ["Customer"], "how": "count", "columns": []},
                      {"q": "Reports/Customers.xlsx", "do": "save", "name": "Reports/Customers.xlsx"})
    assert [d for d, _ in got] == ["find", "read", "sum", "save"] and got[2][1]["count"]
    samples.fill(tmp_path / "s", NOW)
    apply.run(Space(tmp_path / "s"), engine.Run(f, Space(tmp_path / "s"), NOW, "en").work(), tmp_path / "j")
    rows = list(openpyxl.load_workbook(tmp_path / "s/Reports/Customers.xlsx").active.values)
    assert rows[0] == ("Customer", "Total Amount", "Count") and sum(r[2] for r in rows[1:] if r[0] != "Total") == 42


def test_how_many_and_how_much_in_one_notice(office):
    got, _, _ = draft(office, "Tell me how many unpaid invoices there are and what they come to", {"q": "how many unpaid invoices", "do": "find", "folder": "Finance", "names": "Unpaid invoices.csv"}, {"do": "read"}, {"q": "how many", "do": "sum", "by": ["Status"], "how": "count"}, {"q": "what they come to", "do": "sum", "by": ["Status"], "how": "sum", "columns": ["Amount"], "label": "Total"},
                      {"q": "Tell me how many unpaid invoices there are", "do": "note", "text": "{count} unpaid invoices, {sum:Total} in all."})
    assert [d for d, _ in got] == ["find", "read", "note"] and got[2][1]["text"] == "{count} unpaid invoices, {sum:Amount} in all."


@pytest.mark.parametrize("text, n, want", [("{count} files were moved.", 1, "1 file was moved."), ("{count} files were moved.", 2, "2 files were moved."), ("{count} unpaid invoices found", 1, "1 unpaid invoice found"), ("{count}件のファイル", 1, "1件のファイル")])
def test_one_file_was_moved(tmp_path, text, n, want):
    for i in range(n):
        (tmp_path / f"{i}.txt").write_text("x")
    f = flow.tidy({"name": "a", "schedule": "", "steps": [{"id": "s1", "do": "find", "after": [], "set": {"names": "*"}}, {"id": "s2", "do": "note", "after": ["s1"], "set": {"text": text}}]})
    assert engine.Run(f, Space(tmp_path), NOW, "en").work().notes[0]["text"] == want


def test_the_name_ends_where_the_naming_begins():
    from flowforge import mend_en
    assert mend_en.file_names("Copy the price list for 2027 into Sales and call the copy Prices.xlsx", set())[0][1] == "Prices.xlsx"
    assert mend_en.impossible("Put it into Marketing/For print") == [] and mend_en.impossible("Copy it to Backup/Finance and print it") and mend_en.impossible("copy it to Backup/Finance and send me a text when it's done") == ["send me a text when it's done"]


@pytest.mark.parametrize("text, line", [("At quarter to nine in the morning and again at quarter to two, every day, copy the scans", "45 8,13 * * *"), ("On weekdays at half past nine and half past three, look", "30 9,15 * * 1-5"), ('Put a text file in Stock that says "Count the till rolls every Friday."', ""), ("Every day at half past eight in the morning, zip", "30 8 * * *")])
def test_two_times_in_words_and_no_time_in_quotes(text, line):
    said = say_when.when(text)
    assert (cron.build(said) if said else "") == line


@pytest.mark.parametrize("names, want", [(["Invoice 1 2026-11-24.pdf", "Invoice 2 2026-11-30.pdf"], "Invoice {i} {file_date}"), (["Ashcombe warehouse 2026-11-24.txt"], "Ashcombe warehouse {file_date}"), (["Report 2019-01-01.txt"], "")])
def test_a_name_that_was_shown_as_an_example(office, names, want):
    from flowforge import mend_en
    assert mend_en.example_name(names, office["files"]) == want


def test_what_the_flow_does_not_show_gets_a_remark(office, tmp_path):
    """One figure, one name, one heading, one time: whatever the rules and the model have lost, the person reads it."""
    from flowforge import mend_en
    look = {"id": "s1", "do": "find", "after": [], "set": {"folder": "Sales", "names": "Sales_*"}, "from": ""}
    done = lambda *steps, schedule="": flow.tidy({"name": "a", "schedule": schedule, "steps": [look, {"id": "s2", "do": "read", "after": ["s1"], "set": {}, "from": ""}, *steps]})          # noqa: E731
    save = {"id": "s3", "do": "save", "after": ["s2"], "set": {"name": "Reports/All.xlsx"}, "from": ""}
    lost = lambda text, f: mend_en.unsure(text, f, office, [])          # noqa: E731
    assert lost("Join the sales and save them as Reports/All.xlsx", done(save)) == []
    assert lost("Join the sales, only those over £300, as Reports/All.xlsx", done(save)) == ["only those over £300"]
    assert lost("Join the sales with date and amount as Reports/All.xlsx", done(save)) == ["Join the sales with date and amount as Reports/All.xlsx"]
    assert lost("Join the sales of Ashcombe and Dunmere as Reports/All.xlsx", done(save)) == ["Join the sales of Ashcombe and Dunmere as Reports/All.xlsx"]
    assert lost("At 9 and 4 every day join the sales as Reports/All.xlsx", done(save, schedule="0 9 * * *")) and not lost("At 9 and 4 every day join the sales as Reports/All.xlsx", done(save, schedule="0 9,16 * * *"))
    assert lost("If there are more than 5 sales files, save them as Reports/All.xlsx, otherwise tell me", done(save))
    samples.fill(tmp_path / "s", NOW)
    deeds = engine.Run(done(save), Space(tmp_path / "s"), NOW, "en").work().deeds
    assert mend_en.tried("Join the sales as Reports/All.xlsx", done(save), deeds, office) == [] and mend_en.tried("Join the sales as Reports/November.xlsx", done(save), deeds, office) == ["Join the sales as Reports/November.xlsx"]
    assert mend_en.tried("Join the sales. They go into Finance/2026-12", done(save), deeds, office) == ["They go into Finance/2026-12"]


def test_nobody_wants_an_attachment_that_was_not_asked_for(office):
    mail = {"q": "draft an email to archive@example.com", "do": "mail", "to": "archive@example.com", "subject": "Old files", "text": "{count} files were moved.", "attach": True}
    steps = [{"q": "PDFs in Contracts", "do": "find", "folder": "Contracts", "names": "*.pdf"}, {"q": "move them to Archive", "do": "move", "to": "Archive"}, mail]
    assert "attach" not in draft(office, "Move the PDFs in Contracts to Archive, then draft an email to archive@example.com that says how many", *steps)[0][-1][1]
    assert draft(office, "Move the PDFs in Contracts to Archive, then draft an email to archive@example.com and attach them", *steps)[0][-1][1]["attach"]


def test_one_of_several_values(office, tmp_path):
    """"IT; HR": one of them. != keeps those that are none of them."""
    text = "Overtime of the IT and HR people only, as HR/IT and HR overtime.xlsx"
    got, _, f = draft(office, text, {"q": "Overtime of the IT and HR people only", "do": "find", "folder": "HR", "names": "Overtime*.xlsx"}, {"q": "HR/IT and HR overtime.xlsx", "do": "move", "to": "HR/IT"})
    assert [d for d, _ in got] == ["find", "read", "keep", "save"] and got[2][1] == {"column": "Department", "value": "IT; HR"}          # and nothing is moved
    samples.fill(tmp_path / "s", NOW)
    rows = lambda f: {r[1] for r in engine.Run(f, Space(tmp_path / "s"), NOW, "en").work().deeds[0]["table"]["rows"]}          # noqa: E731
    assert rows(f) == {"IT", "HR"}
    f["steps"][2]["set"]["op"] = "!="
    assert rows(f) and not rows(f) & {"IT", "HR"}


def test_the_table_that_was_just_saved_is_zipped(office, tmp_path):
    text = "Add up quantity and amount for each branch, save as Reports/Branches.csv, then zip that file as Reports/Branches.zip"
    got, _, f = draft(office, text, {"q": "each branch", "do": "find", "folder": "Sales", "names": "Sales_*"}, {"do": "read"}, {"q": "Add up quantity and amount for each branch", "do": "sum", "by": ["Branch"], "how": "sum", "columns": ["Quantity", "Amount"]},
                      {"q": "save as Reports/Branches.csv", "do": "save", "name": "Reports/Branches.csv"}, {"q": "zip that file as Reports/Branches.zip", "do": "zip", "name": "Reports/Branches.zip"})
    assert [d for d, _ in got] == ["find", "read", "sum", "save", "find", "zip"]
    samples.fill(tmp_path / "s", NOW)
    apply.run(Space(tmp_path / "s"), engine.Run(f, Space(tmp_path / "s"), NOW, "en").work(), tmp_path / "j")
    assert zipfile.ZipFile(tmp_path / "s/Reports/Branches.zip").namelist() == ["Branches.csv"]


@pytest.mark.parametrize("text, want", [
    ("Which sales were between £300 and £600? Reports/Middle.xlsx", [("Amount", ">=", "300"), ("Amount", "<=", "600")]), ("What we took in on 11 November, as Reports/Day.xlsx", [("Date", "=", "2026-11-11")]),
    ("On the 15th of each month at 10 past 9 the sales as Reports/All.xlsx", []), ("Sales by branch for November as Reports/All.xlsx", []), ("Only where they bought more than 25, as Reports/Many.xlsx", [("Quantity", ">", "25")])])
def test_more_conditions_in_words(office, text, want):
    got, _, _ = draft(office, text, {"q": text[:20], "do": "find", "folder": "Sales", "names": "Sales_*"}, {"do": "read"}, {"q": "Reports", "do": "save", "name": "Reports/x.xlsx"})
    assert [(s["column"], s.get("op", "="), s["value"]) for d, s in got if d == "keep"] == want


def test_an_excel_file_among_the_csv_files_counts_too(office):
    find = {"q": "Which customers bought paper cups", "do": "find", "folder": "Sales", "names": "Sales_*_202611.csv"}
    save = {"q": "Reports/Cups.xlsx", "do": "save", "name": "Reports/Cups.xlsx"}
    assert draft(office, "Which customers bought paper cups? Reports/Cups.xlsx", find, {"do": "read"}, save)[0][0][1]["names"] == "Sales_*_202611.csv;Sales_*_202611.xlsx"
    assert draft(office, "Which customers bought paper cups, going by the CSV files? Reports/Cups.xlsx", find, {"do": "read"}, save)[0][0][1]["names"] == "Sales_*_202611.csv"
    assert draft(office, "Join the sales as Reports/Cups.xlsx", find | {"names": "Sales_*_202611.{csv,xlsx}"}, {"do": "read"}, save)[0][0][1]["names"] == "Sales_*_202611.csv;Sales_*_202611.xlsx"


def test_the_final_version_and_not_the_draft(office):
    got, _, _ = draft(office, "Copy the final version of the supply agreement to Finance", {"q": "the final version of the supply agreement", "do": "find", "folder": "Contracts", "names": "Supply agreement Tindlewood_draft v2.pdf"}, {"q": "Copy it to Finance", "do": "copy", "to": "Finance"})
    assert got[0][1]["names"] == "Supply agreement Tindlewood_final.pdf"


@pytest.mark.parametrize("text, want", [("Make me a price list with 5% on top of every price", True), ("Sort the invoices from the Inbox into folders by supplier", True), ("Remove the empty column from Holiday.xlsx", True), ("Look up the supplier in the stock list", True), ("Sort the invoices into folders by month", False)])
def test_more_that_cannot_be_done(text, want):
    from flowforge import mend_en
    assert bool(mend_en.impossible(text)) == want


def test_a_figure_may_come_as_a_figure(office):
    got, _, _ = draft(office, "Items with fewer than 15 left and none without a level, as Stock/Few.xlsx", {"q": "Items with fewer than 15 left", "do": "find", "folder": "Stock", "names": "Stock list.xlsx"}, {"do": "read"}, {"q": "fewer than 15 left", "do": "keep", "column": "In stock", "op": "<", "value": 15}, {"q": "Stock/Few.xlsx", "do": "save", "name": "Stock/Few.xlsx"})
    assert [s["value"] for d, s in got if d == "keep"] == ["15"]
    value = next(x for x in ai._schema(True)["properties"]["steps"]["items"]["anyOf"] if "value" in x["properties"])["properties"]["value"]
    assert {"type": "number"} in value["anyOf"]


def test_rows_that_are_thrown_out_are_no_files(office):
    """The files that a table was read from must never be thrown away because of "throw out anything under £100"."""
    steps = [{"q": "Join the sales", "do": "find", "folder": "Sales", "names": "Sales_*"}, {"do": "read"}, {"q": "throw out anything under £100", "do": "keep", "column": "Amount", "op": ">=", "value": 100}, {"q": "Reports/Big.xlsx", "do": "save", "name": "Reports/Big.xlsx"}]
    got, _, _ = draft(office, "Join the sales, throw out anything under £100 and save as Reports/Big.xlsx", *steps, {"q": "throw out anything under £100", "do": "trash"})
    assert [d for d, _ in got] == ["find", "read", "keep", "save"]
    got, _, _ = draft(office, "Join the sales, throw out anything under £100, save as Reports/Big.xlsx, then delete the original files", *steps, {"q": "delete the original files", "do": "trash"})
    assert [d for d, _ in got][-1] == "trash"


def test_no_table_is_read_from_pdfs(office):
    got, _, _ = draft(office, "Zip all contracts that are not drafts as Backup/Contracts.zip", {"q": "all contracts that are not drafts", "do": "find", "names": "Contracts/*.pdf;Contracts/*.xlsx"}, {"q": "not drafts", "do": "keep", "column": "Name", "op": "contains", "value": "draft"}, {"q": "Zip all contracts", "do": "zip", "name": "Backup/Contracts.zip"})
    assert [d for d, _ in got] == ["find", "zip"] and got[0][1]["names"].endswith(";!*draft*")


def test_a_folder_per_month_goes_by_the_month_of_each_file(office):
    got, _, _ = draft(office, "The daily reports go into one folder per month inside Daily reports, like Daily reports/2026-09", {"q": "The daily reports", "do": "find", "folder": "Daily reports", "names": "*.txt"}, {"q": "go into one folder per month", "do": "move", "to": "Daily reports/{month}"})
    assert got[1] == ("move", {"to": "Daily reports/{file_month}"})


def test_what_complete_answers_have_shown(office):
    """A check without a choice of files, an order count with columns of its own, a second column that was forgotten, a name that is no address."""
    got, _, _ = draft(office, 'Every working day at 7.45: if the Inbox holds more than 10 files, write me a note "Inbox is filling up"', {"q": "if the Inbox holds more than 10 files", "do": "check", "what": "files", "op": ">=", "n": 10}, {"q": 'write me a note "Inbox is filling up"', "do": "note", "text": "Inbox is filling up", "if": "yes"})
    assert [d for d, _ in got] == ["find", "check", "note"] and got[0][1] == {"folder": "Inbox"} and got[1][1]["n"] == 11
    sales = [{"q": "sales", "do": "find", "folder": "Sales", "names": "Sales_*"}, {"do": "read"}]
    got, _, _ = draft(office, "How many orders did each customer place? Most orders first, Reports/Orders.xlsx", *sales, {"q": "each customer", "do": "sum", "by": ["Customer"], "how": "count", "columns": ["Date", "Item"], "label": "Orders"}, {"q": "Most orders first", "do": "sort", "column": "Orders", "order": "large_first"}, {"q": "Reports/Orders.xlsx", "do": "save", "name": "Reports/Orders.xlsx"})
    assert got[2][1] == {"by": ["Customer"], "how": "count", "label": "Orders"} and got[3][1]["column"] == "Orders"
    got, _, _ = draft(office, "Add up the quantity and the amount per item, biggest amount first, as Reports/Items.xlsx", *sales, {"q": "per item", "do": "sum", "by": ["Item"], "how": "sum", "columns": ["Quantity"]}, {"q": "biggest amount first", "do": "sort", "column": "Quantity", "order": "large_first"}, {"q": "Reports/Items.xlsx", "do": "save", "name": "Reports/Items.xlsx"})
    assert got[2][1]["columns"] == ["Quantity", "Amount"] and got[3][1]["column"] == "Amount"
    got, _, _ = draft(office, "Draft an email to Owen with the sales total", *sales, {"q": "Draft an email to Owen", "do": "mail", "to": "Owen", "subject": "Sales", "text": "{sum:Amount}"})
    assert "to" not in got[-1][1]


def test_an_answer_that_never_ends_is_used_as_far_as_it_goes():
    whole = ai._whole('{"name": "a", "steps": [{"q": "b", "do": "rename", "name": "scan0001.pdf;scan0002')
    assert whole["steps"][0]["name"] == "scan0001.pdf;scan0002" and ai._whole('x {"steps": [], "cannot": []} y') == {"steps": [], "cannot": []}
    with pytest.raises(ValueError):
        ai._whole("no answer at all")


@pytest.mark.parametrize("name", ["round 2", "round 3", "set B"])
def test_the_english_rules_still_set_the_same_drafts_right(name):
    """What the model wrote for the 60 requests of en_a, twice, with two states of the prompt, and for those of en_b in the one run that was measured. The rules were made or repaired with these answers: this guards the rules, it is no measure of them."""
    folder = Path(__file__).parent
    sys.path.insert(0, str(folder.parent / "scripts"))
    import quality
    cases = {c["id"]: c for c in json.loads((folder / f"cases/en_{'b' if name == 'set B' else 'a'}.json").read_text("utf-8"))}
    answers = json.loads((folder / "cases/en_replies.json").read_text("utf-8"))[name]
    assert set(answers) == set(cases)
    done = [quality.one(cases[cid], ai.Draft(SimpleNamespace(gateway=quality.Heard(None, raw)))) for cid, raw in answers.items()]
    assert {r["id"]: r["wrong"] for r in done if r["wrong"]} == {}


def test_more_english_requests_still_become_the_same_flows(tmp_path):
    """Further requests, written together with the rules, with one answer of the model each. The flows were read one by one with the help of generative AI. Three of them are still wrong or only half right (z14, z20, z31): the test shows what a new rule changes."""
    samples.fill(tmp_path / "s", NOW)
    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    import quality
    changed = {}
    for c in json.loads(Path(__file__).with_name("cases").joinpath("en_more.json").read_text("utf-8")):
        got = ai.Draft(SimpleNamespace(gateway=quality.Heard(None, c["raw"]))).make(c["say"], Space(tmp_path / "s"), NOW.date(), "en")
        steps = [[s["do"], *([] if s["when"] == "ok" else [s["when"]]), {k: v for k, v in s["set"].items() if v != flow.SPEC[s["do"]][k][1]}] for s in got["flow"]["steps"]]
        if [steps, got["flow"]["schedule"], got["remarks"]["cannot"]] != [c["steps"], c["schedule"], c["cannot"]]:
            changed[c["id"]] = steps
    assert changed == {}


def test_what_the_second_measurement_has_taught():
    assert say_when.when("Monday, Wednesday and Friday at 5:30 in the morning")["days"] == [1, 3, 5] and say_when.when("Sunday evenings, 20:30, every week")["time"] == "20:30"
    assert say_when.when("月〜金の17:45に")["every"] == "weekday" and say_when.when("Some daily files are missing") is None
    known = {"folders": [], "files": [], "heads": {"a.xlsx": ["番号", "満期日", "best_before", "kilos"]}}
    ops = lambda text: [(c["column"], c["op"], c["value"]) for c in mend.conditions(text, known)]          # noqa: E731
    assert ops("満期日が2026-12-14から2026-12-31まで（両端の日も含む）の契約") == [("満期日", ">=", "2026-12-14"), ("満期日", "<=", "2026-12-31")]
    assert ops("drop everything with a best_before earlier than 2026-12-14") == [("best_before", ">=", "2026-12-14")] and ops("only those with kilos of 25 or more") == [("kilos", ">=", "25")]


@pytest.mark.parametrize("body, want", [("発注はありません", "{table}"), ("発注。", "{table}"), ("発注が必要です。\n\n発注はありません", "発注が必要です。\n\n{table}"), ("{count}件の品物が必要です。{table}を参照してください。{made}に作成しました。", "{count}件の品物が必要です。\n\n{table}"), ("", "{table}"), ("次のとおりです。\n{table}\nお願いします。", "次のとおりです。\n{table}\nお願いします。")])
def test_a_draft_mail_shows_the_rows_and_not_the_other_notice(body, want):
    text = "在庫表で在庫数が発注点より少ない品物を探して、あれば発注メールの下書きを作って。なければ「発注はありません」とお知らせして。"
    f, _ = said({"q": "在庫表", "do": "find", "names": "在庫表.xlsx"}, {"do": "read"}, {"q": "あれば", "do": "check", "what": "rows", "op": ">=", "n": 1}, {"q": "あれば発注メールの下書きを作って", "do": "mail", "if": "yes", "text": body, "subject": "発注", "name": "発注メール.eml"},
                {"q": "なければ「発注はありません」とお知らせして", "do": "note", "if": "no", "text": "発注はありません"}, text=text)
    mail = next(s for s in f["steps"] if s["do"] == "mail")
    assert mail["set"]["text"] == want and f["steps"][-1]["set"]["text"] == "発注はありません"


def test_only_wishes_that_were_made_are_called_impossible():
    text = "Sales の csv を Old に移して。終わったら Slack で知らせて"
    known = {"folders": ["Sales"], "files": [], "heads": {}, "day": tokens.of_day(NOW.date())}
    _, remarks = ai.shape({"steps": [], "cannot": ["印刷", "メール送信", "Slack で知らせて"]}, text, known, "ja")
    assert remarks["cannot"] == ["Slack で知らせて"]
