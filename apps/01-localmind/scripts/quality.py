"""Asks the installed model questions about the sample documents and grades the answers by code.

    python scripts/quality.py [model id]
"""
import re
import sys
import time

from ai_core.core import Core
from localmind.ask import ask
from localmind.documents import Documents

NONE = "NOT_FOUND"
# (question, what the answer has to contain, what it must not contain)
CASES = [
    ("大阪に出張するとき、ホテルは1泊いくらまでですか？", ["13,000"], ["9,000円まで"]),
    ("名古屋に泊まる場合の宿泊費の上限は？", ["10,000|9,000"], ["13,000円まで"]),
    ("出張費の精算はいつまでですか？", ["14日"], []),
    ("会社のパソコンをなくしたら、どうすればいいですか？", ["電話"], []),
    ("領収書をなくしたときは、何を出せばいいですか", ["支払証明書"], []),
    ("入社して4か月の社員は、週に何日まで在宅勤務ができますか", ["3日"], []),
    ("育児休業は何日取れますか？", [NONE], []),
    ("社員食堂の営業時間は？", [NONE], []),
]


def main() -> None:
    core, docs = Core("localmind"), Documents()
    core.runtime.start(sys.argv[1] if len(sys.argv) > 1 else core.settings["fast_model"])
    good = 0
    for question, needs, forbidden in CASES:
        started, text, last = time.perf_counter(), "", ""
        for event in ask(core, docs, question):
            text += event["text"] if event["type"] == "delta" else ""
            last = event["type"]
        tight = re.sub(r"\s", "", NONE if last == "not_found" else text)
        ok = all(re.search(n, tight) for n in needs) and not any(f in tight for f in forbidden)
        good += ok
        print(f"{'OK ' if ok else 'NG '} {time.perf_counter() - started:5.1f}s  {question}  ->  {tight[:110]}", flush=True)
    print(f"{good}/{len(CASES)}  {core.gateway._model_name('local')}")
    core.close()


if __name__ == "__main__":
    main()
