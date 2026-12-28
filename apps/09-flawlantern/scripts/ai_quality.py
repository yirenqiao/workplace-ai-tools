"""What is the opinion of the model worth? Asks it about every alert of the English labelled reports that the rules left open, and lets it improve
the summaries of the two sample reports. It only reads reports: the practice shop is not started.

    python scripts/ai_quality.py [--out file.json]          (with the model that is chosen in the app; takes a while without a GPU)
"""
import json
import sys
import tempfile
import time
from pathlib import Path

from quality import HERE, load

from ai_core.core import Core
from flawlantern import APP, report
from flawlantern.ai import Ask
from flawlantern.desk import Desk

core, count, rows = Core(APP), {}, []
core.runtime.start(core.settings["fast_model"])
with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
    desk = Desk(Path(folder))
    ask = Ask(core, desk)
    try:
        for source in sorted(HERE.glob("en_*.tar.xz")):
            files = load(source)
            answers = json.loads(files.pop("answers.json"))
            for name, raw in sorted(files.items()):
                rid = desk.add(name, raw)
                for g in desk.report(rid)["findings"]:
                    if g["verdict"] != "unsure":
                        continue
                    truth, begun = answers[name][f"{g['plugin']}/{g['places'][0]['id']}"]["label"], time.time()
                    try:
                        e = ask.opinion(rid, g["key"])
                    except Exception as exc:          # an alert without an answer to read, for one
                        e = {"found": False, "code": getattr(exc, "code", type(exc).__name__)}
                    said = e["verdict"] if e["found"] else e.get("code", "no proof")
                    right = "right" if (said == "real") == (truth == "real") and said in ("real", "false") else "wrong" if said in ("real", "false") else "open"
                    count[right] = count.get(right, 0) + 1
                    rows.append({"set": source.name[:4], "report": name, "alert": g["name"], "truth": truth, "said": said, "result": right, "seconds": round(time.time() - begun), "why": e.get("why", ""), "quote": e.get("quote", "")})
                    print("{set} {report} {alert:.36} | truth {truth} | said {said} | {result} | {seconds} s | {why:.120}".format(**rows[-1]), flush=True)
        print(count)
        for r in desk.reports()[:2]:
            draft, begun = report.draft(desk.report(r["id"])), time.time()
            e = ask.polish(r["id"], draft)
            rows.append({"polished": r["name"], "seconds": round(time.time() - begun), "draft": draft, **e})
            print(r["name"], {k: e[k] for k in ("ok", "missing", "new_numbers", "calm")}, rows[-1]["seconds"], "s\n" + e["text"], flush=True)
    finally:
        core.close()
        desk.close()
if "--out" in sys.argv:
    Path(sys.argv[sys.argv.index("--out") + 1]).write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
