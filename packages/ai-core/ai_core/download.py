"""Downloads that can be paused, resumed and are always hash-checked.

A file only gets its final name after its SHA-256 matched, so a file that exists is a good file.
Nothing here starts by itself: the UI calls ``start`` after the user pressed the button.
"""
from __future__ import annotations

import hashlib
import os
import shutil
import tarfile
import threading
import time
import zipfile
from pathlib import Path

import httpx

from . import catalog
from .errors import AIError
from .paths import models_dir, runtime_dir

CHUNK = 1024 * 1024
SPARE = 2 * 1024 ** 3   # keep 2 GB free so that Windows does not get into trouble


def model_items(model: dict) -> list[dict]:
    base = os.environ.get("HF_ENDPOINT", "https://huggingface.co").rstrip("/")
    return [{"url": f"{base}/{model['repo']}/resolve/{model['revision']}/{f['name']}",
             "path": models_dir() / f["name"], "size": f["size"], "sha256": f["sha256"]} for f in model["files"]]


class Download:
    """One download job. ``state``: running / paused / verifying / done / error / cancelled."""

    def __init__(self, job_id: str, items: list[dict], after=None):
        self.id, self.items, self._after = job_id, items, after
        self.total = sum(i["size"] for i in items)
        self.done_bytes = 0
        self.speed = 0.0
        self.state = "running"
        self.error: AIError | None = None
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    # -- control ---------------------------------------------------------
    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self.state, self.error = "running", None
        self._thread = threading.Thread(target=self._run, name=f"download-{self.id}", daemon=True)
        self._thread.start()

    def pause(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=10)
        if self.state == "running":
            self.state = "paused"

    def cancel(self) -> None:
        self.pause()
        self.state = "cancelled"
        for item in self.items:
            self._part(item).unlink(missing_ok=True)

    def wait(self, timeout: float | None = None) -> None:
        if self._thread:
            self._thread.join(timeout)

    def status(self) -> dict:
        left = max(self.total - self.done_bytes, 0)
        return {"id": self.id, "state": self.state, "done": self.done_bytes, "total": self.total,
                "speed": round(self.speed), "eta": round(left / self.speed) if self.speed > 0 else None,
                "error": self.error.as_dict() if self.error else None}

    # -- work ------------------------------------------------------------
    @staticmethod
    def _part(item: dict) -> Path:
        return item["path"].with_name(item["path"].name + ".part")

    def _check_space(self) -> None:
        have = sum(self._part(i).stat().st_size for i in self.items if self._part(i).exists())
        have += sum(i["size"] for i in self.items if i["path"].exists())
        need = max(self.total - have, 0) + (SPARE if self.total > 100 * CHUNK else 0)
        free = shutil.disk_usage(self.items[0]["path"].parent).free
        if self.total > have and free < need:
            raise AIError("disk_full", need_gb=round(need / 1024 ** 3, 1), free_gb=round(free / 1024 ** 3, 1))

    def _run(self) -> None:
        try:
            self._check_space()
            base = 0
            for item in self.items:
                if not (item["path"].exists() and item["path"].stat().st_size == item["size"]):
                    self._patient(item, base)
                    if self._stop.is_set():
                        self.state = "paused"
                        return
                base += item["size"]
                self.done_bytes = base
            if self._after:
                self._after()
            self.state = "done"
        except AIError as exc:
            self.error, self.state = exc, "error"
        except httpx.HTTPStatusError as exc:
            self.error, self.state = AIError("download_http", status=exc.response.status_code), "error"
        except httpx.HTTPError:
            self.error, self.state = AIError("offline"), "error"
        except OSError as exc:
            code = "disk_full" if getattr(exc, "errno", None) == 28 else "disk_write"
            free = shutil.disk_usage(self.items[0]["path"].parent).free
            self.error, self.state = AIError(code, need_gb=round((self.total - self.done_bytes) / 1024 ** 3, 1),
                                             free_gb=round(free / 1024 ** 3, 1)), "error"
        finally:
            self.speed = 0.0

    def _patient(self, item: dict, base: int) -> None:
        """"Too many requests" and "busy" pass: waits as long as the server says, a few times."""
        for attempt in range(4):
            try:
                return self._fetch(item, base)
            except httpx.HTTPStatusError as exc:
                if exc.response.status_code not in (429, 503) or attempt == 3:
                    raise
                said = exc.response.headers.get("retry-after", "")
                if self._stop.wait(min(60., float(said) if said.isdigit() else 3. * 2 ** attempt)):
                    return

    def _fetch(self, item: dict, base: int) -> None:
        part = self._part(item)
        digest = hashlib.sha256()
        have = part.stat().st_size if part.exists() else 0
        if have > item["size"]:
            part.unlink()
            have = 0
        if have:
            with open(part, "rb") as f:
                while block := f.read(CHUNK):
                    digest.update(block)
        self.done_bytes = base + have
        if have < item["size"]:
            headers = {"Range": f"bytes={have}-"} if have else {}
            timeout = httpx.Timeout(30, connect=15)
            with httpx.Client(follow_redirects=True, timeout=timeout, headers={"User-Agent": "genba-ai-core"}) as client:
                with client.stream("GET", item["url"], headers=headers) as resp:
                    resp.raise_for_status()
                    if have and resp.status_code != 206:   # the server ignored the resume request
                        have, digest = 0, hashlib.sha256()
                        self.done_bytes = base
                    mark, mark_bytes = time.monotonic(), self.done_bytes
                    with open(part, "ab" if have else "wb") as f:
                        for block in resp.iter_bytes(CHUNK):
                            f.write(block)
                            digest.update(block)
                            self.done_bytes += len(block)
                            now = time.monotonic()
                            if now - mark >= 1:
                                self.speed = (self.done_bytes - mark_bytes) / (now - mark)
                                mark, mark_bytes = now, self.done_bytes
                            if self._stop.is_set():
                                return
        self.state = "verifying"
        if part.stat().st_size < item["size"]:
            self.state = "running"
            raise AIError("offline")   # the connection ended early; the part file stays for a resume
        if digest.hexdigest() != item["sha256"]:
            part.unlink()
            raise AIError("bad_hash", name=item["path"].name)
        os.replace(part, item["path"])
        self.state = "running"


class DownloadManager:
    def __init__(self):
        self.jobs: dict[str, Download] = {}
        self._lock = threading.Lock()

    def start(self, job_id: str, items: list[dict], after=None) -> Download:
        with self._lock:
            job = self.jobs.get(job_id)
            if job is None or job.state in ("done", "cancelled"):
                job = self.jobs[job_id] = Download(job_id, items, after)
            job.start()
            return job

    def start_model(self, model_id: str) -> Download:
        return self.start(model_id, model_items(catalog.get(model_id)))

    def get(self, job_id: str) -> Download:
        if job_id not in self.jobs:
            raise AIError("no_download")
        return self.jobs[job_id]

    def status(self) -> list[dict]:
        return [job.status() for job in self.jobs.values()]


# --------------------------------------------------------------------------- #
# llama.cpp itself
# --------------------------------------------------------------------------- #
def _inside(root: Path, name: str) -> Path:
    target = (root / name).resolve()
    if not target.is_relative_to(root.resolve()):
        raise AIError("bad_archive")
    return target


def unpack(archive: Path, target: Path) -> None:
    """Extract next to the target first, then rename: a half-extracted runtime never gets used."""
    tmp = target.with_name(target.name + ".new")
    shutil.rmtree(tmp, ignore_errors=True)
    tmp.mkdir(parents=True)
    if archive.name.endswith(".zip"):
        with zipfile.ZipFile(archive) as z:
            for name in z.namelist():
                _inside(tmp, name)
            z.extractall(tmp)
    else:
        with tarfile.open(archive) as t:
            t.extractall(tmp, filter="data")
    shutil.rmtree(target, ignore_errors=True)
    os.replace(tmp, target)
    archive.unlink(missing_ok=True)


def runtime_item(build: str) -> dict:
    info = catalog.runtime()["builds"][build]
    return {"url": info["url"], "path": runtime_dir() / info["url"].rsplit("/", 1)[1],
            "size": info["size"], "sha256": info["sha256"]}
