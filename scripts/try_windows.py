"""Starts a finished package the way a person does, on a real Windows, and looks whether it answers in English.

    python scripts/try_windows.py breachlantern dist        (the folder that holds <App>-windows.zip)
"""
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
app = json.loads((ROOT / "scripts/apps.json").read_text(encoding="utf-8"))[sys.argv[1]]
package, port = Path(sys.argv[2]) / f"{app['file']}-windows.zip", app["port"]
opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def get(path: str) -> str:
    with opener.open(f"http://127.0.0.1:{port}{path}", timeout=5) as reply:
        return reply.read().decode("utf-8")


with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as work:
    with zipfile.ZipFile(package) as z:
        z.extractall(work)
    start = next(Path(work).glob(f"*/Start_{app['file']}.bat"))
    assert (start.parent / "README.txt").exists() and list(start.parent.glob("manual/*_en.pdf"))
    log = Path(work) / "log.txt"
    with log.open("wb") as out:
        run = subprocess.Popen(["cmd", "/c", str(start), "--no-browser"], stdout=out, stderr=out, stdin=subprocess.DEVNULL, env=dict(os.environ, GENBA_AI_HOME=str(Path(work) / "home")))
        try:
            for _ in range(120):
                try:
                    page = get("/")
                    break
                except OSError:
                    if run.poll() is not None:
                        raise SystemExit(f"it stopped by itself:\n{log.read_text(encoding='utf-8', errors='replace')}")
                    time.sleep(1)
            else:
                raise SystemExit(f"no answer after two minutes:\n{log.read_text(encoding='utf-8', errors='replace')}")
            assert f"<title>{app['name']}</title>" in page and '<html lang="en">' in page
            languages = [x["code"] for x in json.loads(get("/api/languages"))]
            assert languages[0] == "en" and set(languages) == {"en", "ja", "zh"}
            assert len(json.loads(get("/api/locale/en"))) > 100
            print(app["name"], "starts on", sys.getwindowsversion(), "and answers in English")
        finally:
            subprocess.run(["taskkill", "/T", "/F", "/PID", str(run.pid)], capture_output=True)
            run.wait(20)
