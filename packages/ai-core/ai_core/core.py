"""Ties the parts together. An application creates one ``Core`` and uses ``core.gateway``."""
from __future__ import annotations

import threading

from . import catalog, download, hardware, recommend
from .embed import Embedder
from .errors import AIError
from .gateway import Gateway
from .healthcheck import HealthCheck
from .runtime import LlamaRuntime
from .settings import Settings
from .store import Store


class Core:
    def __init__(self, app: str = "ai-core"):
        self.app = app
        self.settings = Settings()
        self.store = Store()
        self.runtime = LlamaRuntime()
        self.embedder = Embedder(self.settings)
        self.gateway = Gateway(self.settings, self.store, self.runtime, app)
        self.downloads = download.DownloadManager()
        self.health = HealthCheck(self.runtime)
        self.setup: dict = {"state": "idle"}
        self._hw: dict | None = None
        self._setup_thread: threading.Thread | None = None

    # -- computer ------------------------------------------------------------
    def hardware(self, refresh: bool = False) -> dict:
        if self._hw is None or refresh:
            hw = hardware.detect()
            hw["disk"] = hardware.disk_speed()
            self._hw = hw
        return self._hw

    def has_gpu(self) -> bool:
        return any(g["vram_gb"] >= 3 for g in self.hardware()["gpus"])

    def recommend(self) -> dict:
        return recommend.recommend(self.hardware(), self.health.measured())

    # -- setup: runtime -> model -> start -> health check -----------------------
    def busy(self) -> bool:
        return bool(self._setup_thread and self._setup_thread.is_alive())

    def begin_setup(self, model_id: str, check: bool = True, purpose: str = "fast") -> None:
        """Called only after the user pressed the download button."""
        model = catalog.get(model_id)
        if purpose == "search" and catalog.installed(model) and self.runtime.installed():       # nothing to wait for, even while the other model starts
            self.settings.update({"search_model": model_id})
            if not self.busy():
                self.setup = {"state": "done", "phase": "done", "model": model_id, "purpose": purpose}
            return
        if self.busy():
            raise AIError("setup_busy")
        self.setup = {"state": "running", "phase": "runtime", "model": model_id, "purpose": purpose}
        self._setup_thread = threading.Thread(target=self._setup, args=(model, check, purpose), daemon=True)
        self._setup_thread.start()

    def _finish(self, job: download.Download) -> bool:
        job.wait()
        if job.state == "error" and job.error:
            raise job.error
        if job.state != "done":
            self.setup = dict(self.setup, state=job.state)   # paused or cancelled by the user
            return False
        return True

    def _setup(self, model: dict, check: bool, purpose: str) -> None:
        try:
            self.runtime.check_system()
            if not self.runtime.installed() and not self._finish(self.runtime.install_job(self.downloads, self.has_gpu())):
                return
            self.setup = dict(self.setup, phase="model")
            if not catalog.installed(model) and not self._finish(self.downloads.start_model(model["id"])):
                return
            if purpose == "search":
                self.settings.update({"search_model": model["id"]})
                self.setup = dict(self.setup, state="done", phase="done")
                return
            if purpose == "deep":
                self.settings.update({"deep_model": model["id"]})
                self.setup = dict(self.setup, state="done", phase="done")
                return
            self.setup = dict(self.setup, phase="start")
            self.runtime.start(model["id"], has_gpu=self.has_gpu())
            changes = {"fast_model": model["id"], "setup_done": True}
            if self.settings["engine"] == "none":
                changes["engine"] = "local"
            self.settings.update(changes)
            if check:
                self.setup = dict(self.setup, phase="health")
                self.health.start()
                self.health.wait()
            self.setup = dict(self.setup, state="done", phase="done")
        except AIError as exc:
            self.setup = dict(self.setup, state="error", error=exc.as_dict())

    def autostart(self) -> None:
        """Start the chosen model when the app opens. Never downloads anything."""
        model_id = self.settings["fast_model"]
        if self.settings["engine"] == "none" or not model_id or self.busy():
            return
        try:
            if not catalog.installed(catalog.get(model_id)) or not self.runtime.installed():
                return
        except AIError:
            return
        self.setup = {"state": "running", "phase": "start", "model": model_id, "purpose": "fast"}
        self._setup_thread = threading.Thread(target=self._setup, args=(catalog.get(model_id), False, "fast"), daemon=True)
        self._setup_thread.start()

    def remove_model(self, model_id: str) -> None:
        model = catalog.get(model_id)
        if self.runtime.model_id == model_id:
            self.runtime.stop()
        from .paths import models_dir
        for item in model["files"]:
            (models_dir() / item["name"]).unlink(missing_ok=True)
        if self.embedder.model_id == model_id:
            self.embedder.stop()
        for key in ("fast_model", "deep_model", "search_model"):
            if self.settings[key] == model_id:
                self.settings.update({key: ""})
        self.downloads.jobs.pop(model_id, None)

    def status(self) -> dict:
        s = self.settings.all()
        running = self.runtime.running()
        return {
            "engine": s["engine"], "setup_done": s["setup_done"], "setup": self.setup,
            "local": {"running": running, "loading": self.runtime.loading, "model": self.runtime.model_id,
                      "label": catalog.get(self.runtime.model_id)["label"] if self.runtime.model_id else "",
                      "mode": self.runtime.mode},
            "external": {"ready": self.gateway.external_ready(), "provider": s["provider"],
                         "model": self.gateway._model_name("external") if s["provider"] else ""},
            "search": {"model": s["search_model"], "ready": self.embedder.available(), "running": self.embedder.running()},
            "downloads": self.downloads.status(), "health_busy": self.health.busy(),
        }

    def close(self) -> None:
        self.runtime.stop()
        self.embedder.stop()
