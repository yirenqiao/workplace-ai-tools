"""How long does a question take with the real model, and how long when the memory knows it?

    python -m stratadb --no-browser      (with a fresh sample and both models set up)
    python scripts/timing.py [http://127.0.0.1:8777]

Asks the sample questions of all three languages, then one new question three times: for the AI, reworded, and once more in the same words.
"""
import json
import sys
import time
import urllib.request

BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8777"


def call(path, body=None):
    request = urllib.request.Request(BASE + path, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=600) as r:
        return r.read().decode()


def ask(question, lang="en", person="staff", mode="", expect=""):
    started = time.perf_counter()
    events = [json.loads(x) for x in call("/api/ask", {"question": question, "lang": lang, "person": person, "mode": mode}).splitlines()]
    text = "".join(e["text"] for e in events if e["type"] in ("delta", "memory"))
    kinds = [e["type"] for e in events if e["type"] not in ("start", "delta", "route", "sources", "usage")]
    print(f"{time.perf_counter() - started:6.1f} s  {' '.join(kinds):28} {expect and f'(expected: {expect}) '}{question}  ->  {text}", flush=True)


call("/api/prepare", {})          # the vectors of the sample answers
end = time.monotonic() + 120
while json.loads(call("/api/overview"))["memory"]["engine"]["vectors"] < 7 and time.monotonic() < end:
    time.sleep(1)
for question in ("When is the stocktake?", "Could you tell me when the stocktake is, please?", "When is the stocktake?"):
    ask(question)
for language in ("en", "ja", "zh"):
    tries = json.loads(call(f"/api/tries?lang={language}"))
    call("/api/prepare", {})
    time.sleep(5)
    for x in tries:
        ask(x["question"], language, x["person"], expect=x["expect"])
