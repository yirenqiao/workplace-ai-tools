"""Lets the real ZAP look at the practice shop and keeps its report as the sample of this app. For the author only: needs Docker on Linux.

    python scripts/zap_on_the_range.py <empty work folder>

ZAP runs in a container and gets the address and the key of the shop that this script itself has just started; there is no option for another one.
"""
import json
import os
import subprocess
import sys
from pathlib import Path

from vulndojo import lab
from vulndojo.checks import ordinary_day
from vulndojo.range import HOST, Range

work = Path(sys.argv[1]).resolve()
work.mkdir(parents=True, exist_ok=True)
os.chmod(work, 0o777)          # the user inside the container writes the report here
shop = Range(work / "range")
shop.start(set())
try:
    ordinary_day(shop)
    plan = lab.plan(f"http://{HOST}:{shop._port}", key=shop._key.hex())
    (work / "plan.yaml").write_text(json.dumps(plan), encoding="utf-8")          # JSON is YAML
    subprocess.run(["docker", "run", "--rm", "--network", "host", "-v", f"{work}:/zap/wrk:rw", lab.ZAP, "zap.sh", "-cmd", "-autorun", "/zap/wrk/plan.yaml"], check=True)
finally:
    shop.stop()
report = json.loads((work / "report.json").read_text(encoding="utf-8"))
print({a["name"]: a["count"] for s in report["site"] for a in s["alerts"]})
