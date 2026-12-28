"""Lets the real ZAP look at the practice shop and keeps its report as the sample of this app. For the author only: needs Docker on Linux, or ZAP itself.

    python scripts/zap_on_the_range.py <empty work folder>                      ZAP in a container
    python scripts/zap_on_the_range.py <empty work folder> <.../zap.sh>         an unpacked ZAP on this PC, with Chrome as its browser

ZAP gets the address and the key of the shop that this script itself has just started; there is no option for another one.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

from flawlantern import lab
from flawlantern.checks import ordinary_day
from flawlantern.range import HOST, Range

work, here = Path(sys.argv[1]).resolve(), sys.argv[2] if len(sys.argv) > 2 else ""
work.mkdir(parents=True, exist_ok=True)
os.chmod(work, 0o777)          # the user inside the container writes the report here
shop = Range(work / "range")
shop.start(set())
try:
    ordinary_day(shop)
    plan = json.dumps(lab.plan(f"http://{HOST}:{shop._port}", key=shop._key.hex(), minutes=60))          # JSON is YAML
    if here:
        (work / "plan.yaml").write_text(plan.replace('"/zap/wrk"', json.dumps(str(work))), encoding="utf-8")
        browser = {"rules.domxss.browserid": "chrome-headless", "selenium.chromeArgs.arg(0).argument": "--no-sandbox", "selenium.chromeArgs.arg(0).enabled": "true"}
        command = [here, "-cmd", "-silent", "-dir", str(work / "home"), *(x for k, v in browser.items() for x in ("-config", f"{k}={v}")), "-autorun", str(work / "plan.yaml")]          # -silent: it asks nobody for updates
    else:
        (work / "plan.yaml").write_text(plan, encoding="utf-8")
        command = ["docker", "run", "--rm", "--network", "host", "-v", f"{work}:/zap/wrk:rw", lab.ZAP, "zap.sh", "-cmd", "-autorun", "/zap/wrk/plan.yaml"]
    subprocess.run(command, check=True)
finally:
    shop.stop()
report = json.loads((work / "report.json").read_text(encoding="utf-8"))
print({a["name"]: a["count"] for s in report["site"] for a in s["alerts"]})
