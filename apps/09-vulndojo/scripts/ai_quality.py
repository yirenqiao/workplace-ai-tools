"""What is the opinion of the model worth? Asks it about every alert of the English labelled reports that the rules left open.

    python -m vulndojo --no-browser      (with a model)
    python scripts/ai_quality.py         (takes a while without a GPU; prints one line per alert)
"""
import json
import time
import urllib.request

from quality import HERE, load

BASE = "http://127.0.0.1:8773/"
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def ask(path, body=None, method="GET", kind="application/json"):
    data = body if isinstance(body, bytes) else json.dumps(body).encode() if body is not None else None
    r = opener.open(urllib.request.Request(BASE + path, data, {"Content-Type": kind, "Origin": BASE.rstrip("/")}, method=method), timeout=900)
    return [json.loads(x) for x in r.read().decode().splitlines() if x]


count = {}
for source in sorted(HERE.glob("en_*.tar.xz")):
    files = load(source)
    answers = json.loads(files.pop("answers.json"))
    for name, raw in sorted(files.items()):
        raw = b'--x\r\nContent-Disposition: form-data; name="file"; filename="' + f"{source.name[:4]}-{name}".encode() + b'"\r\n\r\n' + raw + b"\r\n--x--\r\n"
        rid = ask("api/reports", raw, "POST", "multipart/form-data; boundary=x")[0]["id"]
        try:
            for g in ask(f"api/reports/{rid}")[0]["findings"]:
                if g["verdict"] != "unsure":
                    continue
                truth, begun = answers[name][f"{g['plugin']}/{g['places'][0]['id']}"]["label"], time.time()
                e = ask(f"api/reports/{rid}/findings/{g['key']}/opinion", {"lang": "en"}, "POST")[-1]
                said = e.get("verdict", e.get("code")) if e.get("found", True) else "no proof"
                right = "right" if (said == "real") == (truth == "real") and said in ("real", "false") else "wrong" if said in ("real", "false") else "open"
                count[right] = count.get(right, 0) + 1
                print(f"{source.name[:4]} {name} {g['name'][:36]:36} truth {truth:5} said {said:9} {right:5} {time.time() - begun:4.0f} s  {e.get('why', '')[:90]}", flush=True)
        finally:
            ask(f"api/reports/{rid}", method="DELETE")
print(count)
