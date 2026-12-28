"""With Docker: OWASP Juice Shop as the thing to look at, and ZAP as the one who looks.

Both run in a network of their own that Docker cuts off from everything else (``--internal``): not even ZAP itself could reach another address.
The names of the images, of the network and of the target stand here in the code; nothing can be entered.
"""
from __future__ import annotations

import io
import json
import shutil
import subprocess
import sys
import tarfile
import threading
import time

from ai_core.errors import AIError

ZAP = "zaproxy/zap-stable:latest"
JUICE = "bkimminich/juice-shop:latest"
NET, SHOP, SCANNER = "flawlantern-net", "flawlantern-juice-shop", "flawlantern-zap"
TARGET = "http://juice-shop:3000"          # a name that exists only inside the network above
SIZES = {JUICE: 0.6, ZAP: 3.5}          # GB on the disk


def plan(target: str, key: str = "", minutes: int = 10, browser: bool = False) -> dict:
    """What ZAP has to do, in the format of its automation framework. The threshold is low: it shall miss little, and sorting out is the work of this app."""
    jobs = [{"type": "passiveScan-config", "parameters": {"maxAlertsPerRule": 10, "scanOnlyInScope": True}, "rules": []}]
    if key:
        jobs.append({"type": "replacer", "parameters": {"deleteAllRules": True}, "rules": [{"description": "key of the practice shop", "matchType": "req_header", "matchString": "X-Dojo-Key", "matchRegex": False, "replacementString": key}]})
    jobs += [{"type": "spider", "parameters": {"maxDuration": 2}}, *([{"type": "spiderAjax", "parameters": {"maxDuration": 2, "browserId": "firefox-headless", "numberOfBrowsers": 2}}] if browser else []), {"type": "passiveScan-wait", "parameters": {"maxDuration": 3}}, {"type": "activeScan", "parameters": {"maxScanDurationInMins": minutes, "maxAlertsPerRule": 10, "threadPerHost": 4}, "policyDefinition": {"defaultStrength": "Medium", "defaultThreshold": "Low"}},
             {"type": "report", "parameters": {"template": "traditional-json-plus", "reportDir": "/zap/wrk", "reportFile": "report.json"}}]
    return {"env": {"contexts": [{"name": "dojo", "urls": [target], "includePaths": [f"{target}.*"]}], "parameters": {"failOnError": True, "failOnWarning": False, "progressToStdout": True}}, "jobs": jobs}


def _docker(*args: str, data: bytes | None = None, timeout: float = 60) -> subprocess.CompletedProcess:
    flags = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
    return subprocess.run([shutil.which("docker") or "docker", *args], input=data, capture_output=True, timeout=timeout, check=False, **flags)


def _must(*args: str, **kw) -> bytes:
    r = _docker(*args, **kw)
    if r.returncode:
        raise AIError("docker_failed", step=args[0], text=r.stderr.decode("utf-8", "replace").strip()[-200:])
    return r.stdout


class Lab:
    """One run at a time, in the background. ``done`` gets the report."""
    STEPS = ("pull", "shop", "scan", "report")

    def __init__(self, done):
        self.done = done
        self.state: dict = {"state": "idle"}
        self._stop, self._thread = threading.Event(), None

    def status(self) -> dict:
        """none: Docker is not here. off: it is, but its service is not running."""
        docker = "none"
        if shutil.which("docker"):
            try:
                docker = "on" if _docker("version", "--format", "{{.Server.Version}}", timeout=8).returncode == 0 else "off"
            except (OSError, subprocess.TimeoutExpired):
                docker = "off"
        have = [i for i in (JUICE, ZAP) if docker == "on" and _docker("image", "inspect", i).returncode == 0]
        return {"docker": docker, "missing_gb": round(sum(v for k, v in SIZES.items() if k not in have), 1), "images": [{"name": i, "there": i in have} for i in (JUICE, ZAP)], **self.state}

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            raise AIError("lab_busy")
        if self.status()["docker"] != "on":
            raise AIError("docker_off")
        self._stop.clear()
        self.state = {"state": "running", "step": "pull", "begun": time.time()}
        self._thread = threading.Thread(target=self._work, name="lab", daemon=True)
        self._thread.start()

    def cancel(self) -> None:
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._clean()

    def close(self) -> None:
        self.cancel()
        if self._thread:
            self._thread.join(20)

    def _clean(self) -> None:
        """Takes away what this module made, by its own names, and nothing else."""
        for c in (SCANNER, SHOP):
            _docker("rm", "-f", c)
        _docker("network", "rm", NET)

    def _at(self, step: str) -> None:
        if self._stop.is_set():
            raise AIError("cancelled")
        self.state = {**self.state, "step": step}

    def _work(self) -> None:
        try:
            self._at("pull")
            for image in (JUICE, ZAP):
                if _docker("image", "inspect", image).returncode:
                    _must("pull", "-q", image, timeout=3600)
            self._clean()
            self._at("shop")
            _must("network", "create", "--internal", NET)
            _must("run", "-d", "--name", SHOP, "--network", NET, "--network-alias", "juice-shop", JUICE)
            for _ in range(120):
                if b"listening on port" in (r := _docker("logs", SHOP)).stdout + r.stderr:
                    break
                self._at("shop")
                time.sleep(1)
            else:
                raise AIError("docker_failed", step="shop", text="")
            self._at("scan")
            _must("create", "--name", SCANNER, "--network", NET, ZAP, "zap.sh", "-cmd", "-autorun", "/zap/wrk/plan.yaml")
            _must("cp", "-", f"{SCANNER}:/zap", data=_tar("wrk/plan.yaml", json.dumps(plan(TARGET, minutes=5, browser=True)).encode()))
            _docker("start", "-a", SCANNER, timeout=3000)
            self._at("report")
            raw = _must("cp", f"{SCANNER}:/zap/wrk/report.json", "-")
            with tarfile.open(fileobj=io.BytesIO(raw)) as t:
                self.done(t.extractfile(t.getmembers()[0]).read())
            self.state = {"state": "done", "seconds": round(time.time() - self.state["begun"])}
        except AIError as exc:
            self.state = {"state": "idle"} if self._stop.is_set() else {"state": "failed", "error": exc.as_dict()}
        except (OSError, subprocess.SubprocessError, tarfile.TarError, KeyError, AttributeError, IndexError, ValueError) as exc:          # also: no report in the archive
            self.state = {"state": "failed", "error": {"code": "docker_failed", "params": {"step": self.state.get("step", ""), "text": type(exc).__name__}}}
        finally:
            self._clean()


def _tar(name: str, data: bytes) -> bytes:
    """docker cp wants an archive. The folder belongs to the user of ZAP (1000), who has to write the report into it."""
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode="w") as t:
        folder = tarfile.TarInfo(name.split("/")[0])
        folder.type, folder.mode, folder.uid, folder.gid = tarfile.DIRTYPE, 0o755, 1000, 1000
        t.addfile(folder)
        info = tarfile.TarInfo(name)
        info.size, info.uid, info.gid = len(data), 1000, 1000
        t.addfile(info, io.BytesIO(data))
    return out.getvalue()
