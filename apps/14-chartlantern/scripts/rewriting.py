"""Lets the real model rewrite articles and writes down every passage: what it became, what was not used, and why.

    python scripts/rewriting.py out.json visitors sales en-a/04 …          (a sample, or a table in tests/tables)

Whether a passage that was used is right has to be read by a person: this program only counts.
"""
import json
import sys
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(HERE))
from ai_core.core import Core  # noqa: E402

from chartlantern import samples  # noqa: E402
from chartlantern.ai import Ask  # noqa: E402
from chartlantern.desk import Desk  # noqa: E402
from chartlantern.words import words  # noqa: E402

MODEL = "qwen3.5-4b"


def main() -> None:
    out, tables, rows = Path(sys.argv[1]), sys.argv[2:], []
    core = Core("chartlantern")
    core.runtime.start(MODEL)
    core.settings.update({"fast_model": MODEL})
    try:
        with tempfile.TemporaryDirectory() as folder:
            desk = Desk(Path(folder) / "measure.db")
            ask = Ask(core, desk)
            for name in tables:
                file = next((f for f in sorted((HERE / "tests/tables").glob(f"{name}*")) if f.suffix in (".xlsx", ".csv")), None)
                story = desk.create(desk.sample(name) if name in samples.NAMES else desk.add(file.name, file.read_bytes()), 0, None, "en")
                before, start = desk.texts(desk.row(story)["data"]), time.time()
                for event in ask.draft(story, words("en")):
                    if event["type"] == "progress":
                        print(name, "chapter", event["at"] + 1, "of", event["of"], round(time.time() - start), "s", flush=True)
                data = desk.row(story)["data"]
                after, on = desk.texts(data), [c["id"] for c in data["chapters"] if c["on"]]
                rows.append({"table": name, "seconds": round(time.time() - start, 1), "chapters": len(on), "used": event["kept"], "not_used": event["dropped"],
                             "passages": [{"key": k, "old": before[k][0], "new": after[k][0]} for k in before if k.split(".")[0] in on], "refused": [{**x, "old": before[x["key"]][0]} for x in data["dropped"]]})
                out.write_text(json.dumps(rows, ensure_ascii=False, indent=1), encoding="utf-8")
                print(f"{name}: {event['kept']} passages used, {event['dropped']} not used, {rows[-1]['seconds'] / len(on):.0f} s per chapter", flush=True)
    finally:
        core.runtime.stop()


if __name__ == "__main__":
    main()
