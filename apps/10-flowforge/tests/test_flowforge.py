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
    fid = desk.add_flow(steps(("find", {"folder": "in", "names": "*.pdf"}), ("move", {"to": "done/{file_month}"})), desk.add_folder(str(root)), "ja")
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
    other = desk.add_flow(desk.flow(ready)["flow"], desk.flow(ready)["folder"], "ja")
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
    put(root, "t/data.csv", "店,額\n東,100\n西,200\n")
    put(root, "t/result.csv", "old result")
    return steps(("find", {"folder": "in", "names": "a*.txt"}), ("move", {"to": "out", "clash": "replace"}), ("rename", {"name": "{n}_{name}"}), ("copy", {"to": "copies/{today}/deep"}),
                 ("find", {"folder": "old", "names": "*.log"}, ""), ("zip", {"name": "pack/logs.zip", "remove": True}), ("find", {"folder": "tmp"}, ""), ("trash",),
                 ("find", {"folder": "t", "names": "data.csv"}, ""), ("read",), ("sum", {"by": ["店"], "columns": ["額"]}), ("save", {"name": "t/result.csv", "clash": "replace"}), ("note", {"text": "{count}", "name": "note.txt"}))


def test_undo_after_everything(root, tmp_path):
    f = everything(root)
    before, r = state(root), work(root, f)
    assert r.state == "ready" and {d["do"] for d in r.deeds} == {"move", "copy", "zip", "trash", "write"} and state(root) == before
    apply.run(Space(root), r, tmp_path / "j")
    assert (root / "out/001_a0.txt").read_text() == "text 0" and not (root / "old/x.log").exists() and "東,100" in (root / "t/result.csv").read_text(encoding="utf-8-sig")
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
            put(root, rnd.choice(["", "a/", "b/", "a/c/"]) + rnd.choice(["x", "y", "Z", "売上", "r 1"]) + rnd.choice([".txt", ".csv", ".pdf"]), rnd.choice(["k,v\n1,2\n", "k,v\n3,4\n5,6\n"]), rnd.randint(0, 200))
        items = []
        for _ in range(rnd.randint(1, 3)):
            items.append(("find", {"folder": rnd.choice(["", "a", "b"]), "names": rnd.choice(["*", "*.txt", "*.csv", "x*;y*"]), "deep": rnd.random() < .5, "older": rnd.choice([None, 30])}, ""))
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
    assert ran > 200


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
    f = steps(("find", {"names": "*.csv"}), ("read",), ("sum", {"by": ["支店"], "columns": ["金額"]}), ("save", {"name": "sum.csv"}))
    out = rehearse.rehearse(f, tmp_path / "r", NOW)
    days = {d["code"]: d for d in out["days"]}
    assert out["ok"] and days["no_files"]["state"] == "nothing" and days["again"]["own"] == ["sum.csv"]          # tomorrow it would add up its own result
    assert days["other_heading"]["error"]["code"] == "heads_differ" and days["odd_number"]["error"]["code"] == "not_a_number"
    assert "sum.csv" in out["after"] and "sum.csv" not in out["before"]


def test_the_rehearsal_uses_headings_of_the_real_files_but_no_values(desk, root):
    put(root, "s/list.csv", "社員番号,部署,氏名,残業\n1,総務,秘密の人,31\n")
    fid = desk.add_flow(steps(("find", {"folder": "s", "names": "*.csv"}), ("read",), ("sum", {"by": ["部署"], "columns": ["残業"]}), ("save", {"name": "out.xlsx"})), desk.add_folder(str(root)), "ja")
    out = desk.rehearse(fid)
    shown = json.dumps(out, ensure_ascii=False)
    assert out["like"] and out["ok"] and "氏名" in shown and "秘密の人" not in shown and "総務" not in shown


# ---------------------------------------------------------------- tables as offices keep them
def test_a_table_with_a_title_a_total_and_all_kinds_of_numbers(root):
    book = openpyxl.Workbook()
    for r in (["11月の売上"], [], ["日付", "支店", "金額"], [dt.date(2026, 11, 2), "東", "1,200円"], [dt.date(2026, 11, 3), "西", 300], [dt.date(2026, 11, 4), "東", "△200"], [dt.date(2026, 11, 5), "東", "－"], ["合計", None, 1300]):
        book.active.append(r)
    out = io.BytesIO()
    book.save(out)
    put(root, "s.xlsx", out.getvalue())
    r = work(root, steps(("find", {"names": "s.xlsx"}), ("read",), ("sum", {"by": ["支店"], "columns": ["金額"], "total": True}), ("save", {"name": "o.xlsx"}), ("note", {"text": "{sum:金額}"})))
    assert r.state == "ready" and r.steps["s2"]["notes"] == [("totals_left_out", {"n": 1, "name": "s.xlsx"})] and r.notes[0]["text"] == "1,300"
    sheet = openpyxl.load_workbook(io.BytesIO(next(iter(r.contents.values())))).active
    assert [[c.value for c in row] for row in sheet.iter_rows()] == [["支店", "金額"], ["東", 1000], ["西", 300], ["合計", 1300]]


@pytest.mark.parametrize("text, n", [("1,200", 1200), ("１２００", 1200), ("¥1,200", 1200), ("(300)", -300), ("△1,000円", -1000), ("-5.5", -5.5), ("0", 0), ("12kg", 12), ("", None), ("－", None)])
def test_numbers(text, n):
    assert table.number(text) == (None if n is None else Decimal(str(n)))


@pytest.mark.parametrize("text", ["未定", "1,20", "12/3", "東京1", "(300", "1.2.3", "10時"])
def test_no_numbers(text):
    with pytest.raises(ValueError):
        table.number(text)


def test_cents_are_added_exactly_and_zeros_in_front_stay(root):
    put(root, "a.csv", "番号,額\n" + "00123,0.1\n" * 3)
    r = work(root, steps(("find", {"names": "a.csv"}), ("read",), ("sum", {"by": ["番号"], "columns": ["額"]}), ("save", {"name": "o.csv"})))
    assert next(iter(r.contents.values())).decode("utf-8-sig") == "番号,額\r\n00123,0.3\r\n"
    t = table.Table(["a", "b"], [["00123", "=1+1"], ["@cmd", "-5"]])
    sheet = openpyxl.load_workbook(io.BytesIO(table.to_bytes(t, "xlsx", NOW))).active
    assert sheet["A2"].value == "00123" and sheet["B2"].data_type == "s" and sheet["B3"].value == -5
    assert table.to_bytes(t, "csv", NOW).decode("utf-8-sig").splitlines()[1:] == ["00123,'=1+1", "'@cmd,-5"]


def test_japanese_and_chinese_files_and_formulas():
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


@pytest.mark.parametrize("op, value, n", [("=", "東", 2), ("!=", "東", 2), ("contains", "東", 3), ("empty", "", 0)])
def test_keeping_rows_by_text(root, op, value, n):
    put(root, "a.csv", "店,額,日付\n東,5,2026-11-30\n西,10,2026/12/1\n東,,2026年12月2日\n東口,7,2026-10-01\n")
    assert work(root, steps(("find", {"names": "a.csv"}), ("read",), ("keep", {"column": "店", "op": op, "value": value}))).steps["s3"]["n"] == n


@pytest.mark.parametrize("column, op, value, n", [("額", ">=", "7", 2), ("額", "<", "10", 2), ("額", "empty", "", 1), ("日付", "month", "{month}", 2), ("日付", "month", "{last_month}", 1), ("日付", ">=", "2026-12-01", 2), ("日付", "<", "{today}", 4)])
def test_keeping_rows_by_number_and_date(root, column, op, value, n):
    put(root, "a.csv", "店,額,日付\n東,5,2026-11-30\n西,10,2026/12/1\n東,,2026年12月2日\n東口,7,2026-10-01\n")
    assert work(root, steps(("find", {"names": "a.csv"}), ("read",), ("keep", {"column": column, "op": op, "value": value}))).steps["s3"]["n"] == n


def test_one_file_per_value_and_sorting(root):
    put(root, "a.csv", "店,額\n東/1,5\n西,10\n東/1,\n西,9\n")
    r = work(root, steps(("find", {"names": "a.csv"}), ("read",), ("sort", {"column": "額", "down": True}), ("save", {"name": "店/{value}.csv", "split": "店"})))
    assert [d["to"] for d in r.deeds] == ["店/西.csv", "店/東_1.csv"]
    assert [x.decode("utf-8-sig").split() for x in r.contents.values()] == [["店,額", "西,10", "西,9"], ["店,額", "東/1,5", "東/1,"]]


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
    ({"s3": {"columns": ["売上金額"]}}, "no_column", "columns", ["金額"]), ({"s1": {"folder": "うりあげ/売り上げ", "names": "*"}}, "folder_missing", None, None), ({"s1": {"folder": "売り上げ"}}, "folder_missing", "folder", "売上"),
    ({"s3": {"columns": ["備考"]}}, "not_a_number", "odd", "skip"), ({"s4": {"name": "a/b.csv", "clash": "stop"}}, "name_taken", "clash", "number")])
def test_mistakes_come_with_a_way_to_mend_them(root, change, code, fix, value):
    put(root, "売上/a.csv", "支店,金額（円）,備考\n東,5,急ぎ\n西,6,\n")
    put(root, "a/b.csv")
    f = steps(("find", {"folder": "売上", "names": "*.csv"}), ("read",), ("sum", {"by": ["支店"], "columns": ["金額"]}), ("save", {"name": "o.csv"}))
    for s in f["steps"]:
        s["set"] |= change.get(s["id"], {})
    if code == "no_column":
        f["steps"][2]["set"]["columns"] = ["売上金額"]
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
    put(root, "a.csv", "品,数\n紙,3\n")
    f = steps(("find", {"names": "a.csv"}), ("read",), ("mail", {"to": "a@example.com", "subject": "発注 {count}件\nBcc: evil@example.com", "text": "{table}", "name": "m/{today}", "attach": True}))
    r = work(root, f)
    m = email.message_from_bytes(next(iter(r.contents.values())), policy=default)
    assert m["X-Unsent"] == "1" and m["To"] == "a@example.com" and m["Subject"] == "発注 1件 Bcc: evil@example.com" and m["Bcc"] is None and "紙 / 3" in m.get_body().get_content()
    assert [a.get_filename() for a in m.iter_attachments()] == ["a.csv"] and work(root, f).digest() == r.digest()
    f["steps"][2]["set"]["to"] = "nobody"
    assert work(root, f).error["code"] == "bad_address"


# ---------------------------------------------------------------- dates and schedules
@pytest.mark.parametrize("text, after, then", [
    ("0 9 * * 1", "2026-12-14T09:00", "2026-12-21T09:00"), ("30 8 1 * *", "2026-12-14T09:00", "2027-01-01T08:30"), ("0 18 L * *", "2027-02-01T00:00", "2027-02-28T18:00"), ("0 18 L 2 *", "2027-03-01T00:00", "2028-02-29T18:00"),
    ("*/15 9-17 * * mon-fri", "2026-12-18T17:45", "2026-12-21T09:00"), ("0 0 29 2 *", "2026-01-01T00:00", "2028-02-29T00:00"), ("0 9 13 * 5", "2026-12-14T09:00", "2026-12-18T09:00"), ("5 0 * 8 7", "2026-12-14T09:00", "2027-08-01T00:05")])
def test_cron(text, after, then):
    assert cron.Cron(text).next(dt.datetime.fromisoformat(after)) == dt.datetime.fromisoformat(then)


@pytest.mark.parametrize("text", ["", "* * * *", "60 * * * *", "* 24 * * *", "* * 0 * *", "* * * 13 *", "* * * * 8", "a * * * *", "5-1 * * * *", "*/0 * * * *", "0 0 30 2 *", "0 0 * * * *", "-1 * * * *", "+5 * * * *"])
def test_no_cron(text):
    with pytest.raises(AIError):
        cron.Cron(text)


@pytest.mark.parametrize("text", ["", "0 9 * * *", "30 8 * * 1-5", "0 17 * * 1,3", "5 10 25 * *", "0 18 L * *", "*/5 * * * *"])
def test_schedule_and_screen_say_the_same(text):
    assert cron.build(cron.simple(text)) == text.replace("1-5", "1-5")


def test_dates_in_names():
    day = dt.date(2026, 12, 14)
    for name, want in (("請求書_20261130", (2026, 11, 30)), ("日報 2026-11-05", (2026, 11, 5)), ("2026年11月分", (2026, 11, 1)), ("202610_売上", (2026, 10, 1)), ("議事録", (2026, 12, 14)), ("0901234567890", (2026, 12, 14)), ("20261350", (2026, 12, 14))):
        assert tokens.date_of(name, day) == dt.date(*want), name
    assert tokens.fill("{today}/{name}", {"today": "{name}", "name": "x"}) == "{name}/x"          # one pass only


# ---------------------------------------------------------------- words -> flow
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
    put(root, "売上/a.csv", "支店,金額\n東,秘密の値\n")
    put(root, "memo.txt", "秘密の文")
    text, known = ai.look(Space(root))
    assert "a.csv [支店, 金額]" in text and "秘密" not in text and known["folders"] == ["売上"]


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
        d = c.get("/api/home?lang=ja").json()
        folder = d["folders"][0]
        got = events(c.post("/api/draft", json={"text": "受信のPDFを移して。Slackにも知らせて", "folder": folder["id"], "lang": "ja"}))
        assert [e["do"] for e in got if e["type"] == "step"] == ["find", "move"]
        result = got[-1]
        assert result["type"] == "result" and result["problems"] == [] and result["remarks"]["cannot"] == ["Slack"] and result["place"] == "local"
        fid = c.post("/api/flows", json={"flow": result["flow"], "folder": folder["id"], "lang": "ja"}).json()["id"]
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
        folder = c.get("/api/home?lang=ja").json()["folders"][0]
        got = events(c.post("/api/draft", json={"text": "受信のPDFを移して", "folder": folder["id"], "lang": "ja"}))[-1]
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
        samples.fill(root / "s", "fr", NOW)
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
    put(root, "a.csv", "店,額\n東,5\n西,7\n")
    f = steps(("find", {"names": "a.csv"}), ("read",), ("save", {"name": "b.xlsx"}))
    real, sizes, seen = table.to_bytes, iter((0, 1, 5)), set()
    monkeypatch.setattr(table, "to_bytes", lambda *a: real(*a) + b"\0" * next(sizes))
    for _ in range(3):
        seen.add(work(root, f).digest())
    assert len(seen) == 1


def test_after_saving_the_originals_go_on(root):
    """「集計して保存し、元の CSV は処理済みへ」: the files that were read are meant, not the new one."""
    put(root, "a.csv", "店,額\n東,5\n")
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
    names = [unicodedata.normalize("NFD", "受信/ガイド.pdf"), "受信/ two  words .pdf", unicodedata.normalize("NFD", "ばら/プラン.pdf")]
    for n in names:
        put(root, n, n)
    before, r = state(root), work(root, steps(("find", {"deep": True, "names": "*.pdf"}), ("move", {"to": "済"})))
    assert [d["to"] for d in r.deeds] == ["済/プラン.pdf", "済/two  words .pdf", "済/ガイド.pdf"]
    apply.run(Space(root), r, tmp_path / "j")
    assert len(rehearse.tree(root / "済")) == 3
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
    put(root, "a.csv", "支店,金額\n東,5\n")
    f = {"write": steps(("find", {"names": "a.csv"}), ("read",), ("save", {"name": "x/new.csv"})), "copy": steps(("find", {"names": "a.csv"}), ("copy", {"to": "x", "name": "new"})), "zip": steps(("find", {"names": "a.csv"}), ("zip", {"name": "x/new.zip"})),
         "replace": steps(("find", {"names": "a.csv"}), ("read",), ("save", {"name": "x/new.csv", "clash": "replace"})), "move": steps(("find", {"names": "a.csv"}), ("move", {"to": "x", "name": "new"}))}[do]
    if do == "replace":
        put(root, "x/new.csv", "the old one")
    r = work(root, f)
    with pytest.raises(KeyboardInterrupt):
        apply.run(Space(root), r, tmp_path / "j", stop_after=0, late=late)
    theirs = put(root, r.deeds[0]["to"], "written by a person before the next start")
    left = apply.recover(tmp_path / "j")
    assert theirs.read_text() == "written by a person before the next start" and (root / "a.csv").read_text(encoding="utf-8") == "支店,金額\n東,5\n"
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
