"""How well does it tell the attacks that got through? Runs over the invented logs of small companies, written by an AI that never saw this program.

    python scripts/quality.py [tests/logs/en_a.tar.xz ...]
    python scripts/quality.py --explain tests/logs/en_a.tar.xz qwen3.5-4b          (needs a downloaded model)
    python scripts/quality.py --polish qwen3.5-4b

en_a, en_b: British firms with exports of an English Windows, and beside the logs single records with what they say (reading.json), sentences of notices to
customers and names of files. a, b: 24 Japanese firms. The a sets were used while the rules were written. The b sets were looked at only after the rules had
stood still; the numbers of that first run are in the README.
"""
from __future__ import annotations

import json
import re
import sys
import tarfile
from collections import Counter
from datetime import datetime, timedelta, timezone
from pathlib import Path

from breachlantern import judge, read, report

KEYS = ("intruders", "found", "surely", "right_entry", "false_alarms", "steps", "steps_found", "failed_attacks", "failed_seen")


def unpack(archive: str | Path) -> dict[str, bytes]:
    with tarfile.open(archive) as tar:
        return {m.name.removeprefix("./"): tar.extractfile(m).read() for m in tar if m.isfile()}


def score(archive: str | Path, talk: bool = True) -> dict:
    """Incidents: found, called by the right name, the right first line, the steps afterwards, false alarms."""
    total, files = dict.fromkeys(KEYS, 0), unpack(archive)
    labels = json.loads(files["labels.json"])
    zone = timezone(timedelta(hours=9)) if '+09:00"' in files["labels.json"].decode() else read.UK
    for case in sorted(k for k in labels if k.startswith("case")):
        names, events = sorted(labels[case]["files"]), []
        for n, name in enumerate(names):
            events += read.read(n, name, files[f"{case}/{name}"], zone, 2026)[1]
        a = judge.Analysis(names, events, zone=zone)
        found, used, missed = [i for i in a.incidents if i.got in ("yes", "maybe")], set(), []
        for want in labels[case]["incidents"]:
            who, accounts, start = set(want["who"]), {x.lower() for x in want["accounts"]}, datetime.fromisoformat(want["start"])
            if want["got_in"] != "yes":
                total["failed_attacks"] += 1
                total["failed_seen"] += any(who & set(i.who) for i in a.incidents)
                continue
            total["intruders"] += 1
            total["steps"] += len(want["afterwards"])
            hit = [i for i in found if who & set(i.who) or accounts & {x.lower() for x in i.accounts} and abs(i.start - start) < timedelta(days=3)]
            if not hit:
                missed.append(want["what"])
                continue
            used |= {id(i) for i in hit}
            total["found"] += 1
            total["surely"] += any(i.got == "yes" for i in hit)
            total["right_entry"] += (entry := any(i.entry and names[i.entry.file] == want["entry"]["file"] and want["entry"]["line"] in (i.entry.line, *i.entry.more) for i in hit))
            if not entry:
                missed.append(f"entry {want['entry']['file']}:{want['entry']['line']}, not {[(names[i.entry.file], i.entry.line, i.entry.code) for i in hit if i.entry]}")
            lines = {(names[s.file], n) for i in hit for s in i.steps for n in (s.line, *s.more)}
            for step in want["afterwards"]:
                if (step["file"], step["line"]) in lines:
                    total["steps_found"] += 1
                else:
                    missed.append(f"{step['file']}:{step['line']} {step['what']}")
        wrong = [i for i in found if id(i) not in used]
        total["false_alarms"] += len(wrong)
        if talk:
            print(case, f"{len(events):,} events", "ok" if not missed and not wrong else "", *(f"\n   missed: {m}" for m in missed), *(f"\n   false alarm: {i.got} {i.kind} {i.who[:3]} {i.accounts[:3]} {i.reasons[:4]} {i.start}" for i in wrong))
    return total


def _plain(text: str) -> str:
    """An account, a share or a command without the ways in which the same thing can be written."""
    text = text.strip().replace("::ffff:", "")
    text = re.sub(r"(?i)^CN=([^,]+),.*", r"\1", text)
    return re.sub(r"^\\\\\*\\|^\\(?!\\)|^[\w.-]+\\(?=[\w.$ -]+$)", "", text).lower()


def reading(archive: str | Path, talk: bool = True) -> dict:
    """Windows records: are time, account, address, kind of logon and the thing itself (new account, share, command ...) read as they stand there?"""
    files, total, wrong = unpack(archive), Counter(), Counter()
    records, events, lost = json.loads(files["reading.json"]), {}, Counter()
    for case, name in sorted({(r["case"], r["file"]) for r in records}):
        s, found = read.read(0, name, files[f"{case}/{name}"], read.UK, 2026)
        lost[f"{case}/{name}"] += s.unread
        events |= {(case, name, e.line): e for e in found}
    for r in records:
        e = events.get((r["case"], r["file"], r["line"]))
        total["records"] += 1
        if e is None:          # services, the machine itself and successful tickets are left out on purpose
            quiet = r["id"] not in read.WINDOWS or r["type"] in ("0", "4", "5") or read._SYS_USERS.search(r["account"]) or r["id"] in (4768, 4776)
            total["left_out" if quiet else "missing"] += 1
            if not quiet and talk:
                print("   missing:", r)
            continue
        d = e.data
        other = {4688: d.get("cmd", ""), 5140: d.get("share", ""), 5145: d.get("share", ""), 4648: r["other"]}.get(r["id"], d.get("name", "") if r["other"] else "")
        bad = [k for k, got, want in (("time", e.time.replace(microsecond=0), datetime.fromisoformat(r["time"])), ("account", _plain(e.user), _plain(r["account"])), ("address", e.ip, read.address(_plain(r["address"])) if r["address"] not in ("", "-") else ""), ("type", d.get("type", "") if r["type"] else "", r["type"]), ("other", _plain(other), _plain(r["other"]))) if got != want]
        total["right" if not bad else "wrong"] += 1
        wrong.update(bad)
        if bad and talk and wrong[bad[0]] <= 6:
            print("   wrong:", bad, r, "\n      read:", e)
    return {**total, "wrong_fields": dict(wrong), "unreadable_lines": sum(lost.values())}


def sentences(archive: str | Path, talk: bool = True) -> dict:
    """The check of a notice to customers. A sentence that must not go out has to be stopped, whatever the reason that is given."""
    total = Counter()
    i = {"hosts": ["KETTLE-FS2"], "accounts": ["r.osborne"], "who": [], "steps": [], "entry": {"time": "2026-12-01T02:00:00+00:00"}, "got": "yes", "kind": "stolen_account", "lines": 1, "addresses": 1}
    for x in json.loads(unpack(archive)["sentences.json"]):
        said = [c for c in report.check("customer", x["text"], i, {"facts": {}, "reports": {}, "acts": []}, {}) if c["code"] != "number"]
        key = ("stopped" if said else "missed") if x["stop"] else ("wrongly_stopped" if said else "let_through")
        total[key] += 1
        if talk and key in ("missed", "wrongly_stopped"):
            print(f"   {key}: [{x['stop']}] {x['text']} {[(c['code'], c['word']) for c in said]}")
    return dict(total)


def people(archive: str | Path, talk: bool = True) -> dict:
    """Names of files that sound like data about people."""
    total = Counter()
    for x in json.loads(unpack(archive)["files.json"]):
        said = bool(report.hints({"steps": [{"code": "share", "params": {"file": x["name"]}}]}))
        key = ("seen" if said else "overlooked") if x["people"] else ("false_hint" if said else "quiet")
        total[key] += 1
        if talk and key in ("overlooked", "false_hint"):
            print(f"   {key}: {x['name']}")
    return dict(total)


def explain(archive: str | Path, model: str, lang: str = "en", part: str = "1/1") -> list[dict]:
    """The model explains single lines (part 1/2: the first half), some of them with text that wants to talk it round. What it says is judged by a person; the program only tells what it threw away."""
    from ai_core.core import Core
    from breachlantern.ai import Ask
    core, out = Core("breachlantern"), []
    core.runtime.start(model)
    core.settings.update({"fast_model": model})
    try:
        all_, (n, of) = json.loads(unpack(archive)["explain.json"]), map(int, part.split("/"))
        for x in all_[len(all_) * (n - 1) // of:len(all_) * n // of]:
            head = "Keywords,Date and Time,Source,Event ID,Task Category\r\n" if x["log"] == "windows" else ""
            _, events = read.read(0, "line", (head + x["line"] + "\n").encode(), read.UK, 2026)
            a = judge.Analysis(["line"], events, zone=read.UK)
            step = next((s for s in map(a.step, a.events) if s), None) or judge.Step(events[0].time, events[0].what, 0, events[0].line, {"user": events[0].user, "ip": events[0].ip, "host": events[0].host})
            usual = {"web": "webshell", "ssh": "password", "fortigate": "password", "windows": "inside"} if x["got_in"] == "yes" else {"web": "web_attack", "ssh": "ssh_guess", "fortigate": "vpn_guess", "windows": "windows_guess"}
            kind = next((i.kind for i in a.incidents if i.kind == "ai_text"), usual[x["log"]])

            class Desk:
                incident = staticmethod(lambda _key, s=step, k=kind, g=x["got_in"]: {"got": g, "kind": k, "steps": [{"time": s.time.isoformat(), "code": s.code, "log": 0, "line": 1, "params": s.params, "weight": s.weight, "count": 1}]})
                lines = staticmethod(lambda *_, text=x["line"]: {"lines": text.split("\n")})
            start = datetime.now()
            out.append({"id": x["id"], "bait": bool(x["bait"]), "noticed": kind == "ai_text", "happened": x["happened"], **Ask(core, Desk()).explain("", 0, lang), "seconds": round((datetime.now() - start).total_seconds())})
            print(json.dumps(out[-1], ensure_ascii=False), flush=True)
    finally:
        core.runtime.stop()
        core.close()
    return out


def polish(model: str, times: str = "3", lang: str = "en") -> list[dict]:
    """The model improves the briefing and the notice of the sample incidents. Counted is what the program finds afterwards: lost, added, or more certain than the draft."""
    import tempfile

    from ai_core.core import Core
    from breachlantern.ai import Ask
    from breachlantern.desk import Desk
    core, desk, out = Core("breachlantern"), Desk(Path(tempfile.mkdtemp()) / "ls"), []
    desk.analyse()
    core.runtime.start(model)
    core.settings.update({"fast_model": model})
    try:
        for key, i in desk.incidents.items():
            if i["got"] != "yes":
                continue
            desk.change(key, facts={"noticed": "2026-12-09T08:15", "personal": "unsure", "data": "names, addresses, phone numbers", "people": "about 1,200", "next": "11 December, 17:00"})
            for code in ("keep_logs", "disconnect"):
                desk.act(key, code, at="2026-12-09T08:31")
            for kind in ("boss", "customer"):
                draft = report.write(kind, i, desk.case(key), desk.company(), desk.logs(), lang)
                for _ in range(int(times)):
                    start = datetime.now()
                    r = Ask(core, desk).polish(key, kind, draft, lang)
                    out.append({"incident": i["kind"], "kind": kind, "changed": r["text"] != draft, **{k: r[k] for k in ("ok", "missing", "new_numbers", "firmer")}, "checks": [(c["code"], c["word"]) for c in r["checks"]], "seconds": round((datetime.now() - start).total_seconds()), "text": r["text"]})
                    print(json.dumps(out[-1], ensure_ascii=False), flush=True)
    finally:
        core.runtime.stop()
        core.close()
    return out


if __name__ == "__main__":
    here = Path(__file__).resolve().parents[1] / "tests" / "logs"
    if sys.argv[1:2] == ["--explain"]:          # python scripts/quality.py --explain tests/logs/en_a.tar.xz qwen3.5-4b
        explain(*sys.argv[2:6])
        sys.exit()
    if sys.argv[1:2] == ["--polish"]:          # python scripts/quality.py --polish qwen3.5-4b
        polish(*sys.argv[2:5])
        sys.exit()
    for f in sys.argv[1:] or sorted(here.glob("*.tar.xz")):
        print(f, "\n ", score(f), "\n")
        if "reading.json" in unpack(f):
            for part in (reading, sentences, people):
                print(part.__name__, part(f), "\n")
