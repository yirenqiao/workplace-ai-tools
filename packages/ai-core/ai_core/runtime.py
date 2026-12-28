"""Runs a local model with llama.cpp's own server, listening on 127.0.0.1 only.

fast mode: an ordinary model kept in memory.
deep mode: a large MoE model. With a GPU, llama.cpp's MoE cache is used (--moe-cache-fit).
Without one, the file is memory-mapped, so the parts that do not fit in memory are read from the
SSD when they are needed. Slow, but the answer is the same; meant for the night.
"""
from __future__ import annotations

import atexit
import json
import os
import secrets
import socket
import subprocess
import sys
import threading
import time
from collections.abc import Iterator

import httpx
import psutil

from . import catalog, download
from .errors import AIError
from .paths import data_dir, runtime_dir

_NO_WINDOW = {"creationflags": 0x08000000} if sys.platform == "win32" else {}


def client(timeout: float = 600) -> httpx.Client:
    # trust_env=False: traffic to this PC must never go through a company proxy
    return httpx.Client(trust_env=False, timeout=httpx.Timeout(timeout, connect=5))


def _tie_to_us(proc: subprocess.Popen):
    """Windows: closing the console window ends Python at once, without atexit. A job object makes sure that the model
    (several GB of memory) ends with it. Returns the handle, which has to stay open."""
    if sys.platform != "win32":
        return None
    import ctypes
    from ctypes import wintypes
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel.CreateJobObjectW.restype = wintypes.HANDLE
    kernel.SetInformationJobObject.argtypes = [wintypes.HANDLE, ctypes.c_int, ctypes.c_void_p, wintypes.DWORD]
    kernel.AssignProcessToJobObject.argtypes = [wintypes.HANDLE, wintypes.HANDLE]
    job = kernel.CreateJobObjectW(None, None)
    limits = (ctypes.c_uint64 * 18)()       # JOBOBJECT_EXTENDED_LIMIT_INFORMATION, 144 bytes on 64-bit Windows
    ctypes.cast(ctypes.byref(limits, 16), ctypes.POINTER(wintypes.DWORD))[0] = 0x2000     # LimitFlags = KILL_ON_JOB_CLOSE
    if job and kernel.SetInformationJobObject(job, 9, ctypes.byref(limits), ctypes.sizeof(limits)):
        kernel.AssignProcessToJobObject(job, int(proc._handle))
    return job


def reap(exe: str) -> int:
    """Ends model processes of this program whose parent is gone, for example after a crash or a power cut of the app."""
    gone = 0
    for p in psutil.process_iter(["pid", "ppid"]):
        try:
            if p.info["pid"] != os.getpid() and exe in p.cmdline() and (p.info["ppid"] in (0, 1) or not psutil.pid_exists(p.info["ppid"])):
                p.terminate()
                gone += 1
        except psutil.Error:
            continue
    return gone


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


MSVC_MIN = (14, 40)     # std::mutex changed in 14.40; programs built with it need at least this version


def _msvc_version() -> tuple[int, int]:
    """Version of msvcp140.dll that Windows would load; (0, 0) when there is none."""
    import ctypes
    try:
        dll = ctypes.WinDLL("msvcp140.dll")
    except OSError:
        return 0, 0
    path = ctypes.create_unicode_buffer(1024)
    ctypes.windll.kernel32.GetModuleFileNameW(ctypes.c_void_p(dll._handle), path, 1024)
    api = ctypes.WinDLL("version.dll")
    data = ctypes.create_string_buffer(api.GetFileVersionInfoSizeW(path, None) or 1)
    info, size = ctypes.c_void_p(), ctypes.c_uint()
    if not api.GetFileVersionInfoW(path, 0, len(data), data) or not api.VerQueryValueW(data, "\\", ctypes.byref(info), ctypes.byref(size)):
        return 0, 0
    number = ctypes.cast(info, ctypes.POINTER(ctypes.c_uint32))[2]      # VS_FIXEDFILEINFO.dwFileVersionMS
    return number >> 16, number & 0xFFFF


class LlamaRuntime:
    LOG = "llama-server.log"

    def __init__(self):
        self._proc: subprocess.Popen | None = None
        self._lock = threading.RLock()
        self._url = ""
        self._key = ""
        self.model_id = ""
        self.mode = ""
        self.loading = False
        atexit.register(self.stop)

    # -- llama.cpp binary --------------------------------------------------
    @staticmethod
    def build(has_gpu: bool) -> str:
        if sys.platform == "win32":
            return "windows-gpu" if has_gpu else "windows-cpu"
        if sys.platform.startswith("linux"):
            return "linux-cpu"
        raise AIError("os_unsupported")

    @staticmethod
    def _exe():
        override = os.environ.get("LLAMA_SERVER")
        if override:
            return override
        name = "llama-server.exe" if sys.platform == "win32" else "llama-server"
        version = catalog.runtime()["version"]
        for path in sorted(runtime_dir().glob(f"{version}*/**/{name}")):
            return str(path)
        return None

    def installed(self) -> bool:
        return self._exe() is not None

    @staticmethod
    def check_system() -> None:
        """The Windows build of llama.cpp needs a recent Microsoft C++ runtime.

        With an older one it starts, but hangs or crashes at the first question. So this is said
        before a large download, not after it.
        """
        if sys.platform == "win32" and not os.environ.get("LLAMA_SERVER") and _msvc_version() < MSVC_MIN:
            raise AIError("vc_runtime_missing")

    def install_job(self, manager: download.DownloadManager, has_gpu: bool) -> download.Download:
        build = self.build(has_gpu)
        item = download.runtime_item(build)
        target = runtime_dir() / f"{catalog.runtime()['version']}-{build}"
        return manager.start("runtime", [item], after=lambda: download.unpack(item["path"], target))

    # -- process -----------------------------------------------------------
    def running(self) -> bool:
        return self._proc is not None and self._proc.poll() is None and not self.loading

    def start(self, model_id: str, mode: str = "fast", has_gpu: bool = False, ctx: int = 8192,
              timeout: float = 600) -> None:
        """Start (or switch to) a model and wait until it answers."""
        with self._lock:
            if self.running() and (self.model_id, self.mode) == (model_id, mode):
                return
            model = catalog.get(model_id)
            exe = self._exe()
            if not exe:
                raise AIError("runtime_missing")
            if not catalog.installed(model):
                raise AIError("model_missing", model=model["label"])
            self.stop()
            if mode == "fast" and model["size"] > psutil.virtual_memory().available * 1.05:
                raise AIError("memory_short", model=model["label"])
            port, self._key = _free_port(), secrets.token_urlsafe(24)
            cmd = [*([sys.executable] if exe.endswith(".py") else []), exe, "-m", str(catalog.model_path(model)), "--host", "127.0.0.1", "--port", str(port),
                   "--no-ui", "--offline", *self._options(mode, has_gpu, ctx)]
            env = dict(os.environ, LLAMA_API_KEY=self._key)   # not on the command line: other users could read it
            if sys.platform == "win32":     # vcruntime140.dll comes with Python
                env["PATH"] = os.path.dirname(sys.executable) + os.pathsep + env.get("PATH", "")
            reap(exe)
            log = open(data_dir() / self.LOG, "wb")  # noqa: SIM115 - owned by the child process
            self.loading, self.model_id, self.mode = True, model_id, mode
            self._url = f"http://127.0.0.1:{port}"
            try:
                self._proc = subprocess.Popen(cmd, stdout=log, stderr=log, stdin=subprocess.DEVNULL, env=env, **_NO_WINDOW)
                self._job = _tie_to_us(self._proc)
                self._wait_ready(timeout)
            except OSError as exc:
                raise AIError("runtime_broken") from exc
            except AIError:
                self.stop()
                raise
            finally:
                log.close()
                self.loading = False

    @staticmethod
    def _options(mode: str, has_gpu: bool, ctx: int) -> list[str]:
        out = ["-c", str(ctx), "-np", "1", "--jinja"]
        if mode == "deep":
            # --no-repack: otherwise llama.cpp copies the CPU weights into memory it can never give back.
            # Measured with a 17 GB model on a 16 GB PC: 13.8 GB -> 0.6 GB of private memory, 1.8 -> 6 tokens/s.
            out.append("--moe-cache-fit" if has_gpu else "--no-repack")
        return out

    def _wait_ready(self, timeout: float) -> None:
        end = time.monotonic() + timeout
        with client(5) as http:
            while time.monotonic() < end:
                if self._proc is None or self._proc.poll() is not None:
                    raise AIError("model_crashed", model=self.model_id)
                try:
                    if http.get(self._url + "/health").status_code == 200:
                        return
                except httpx.HTTPError:
                    pass
                time.sleep(0.3)
        raise AIError("model_timeout", model=self.model_id)

    def stop(self) -> None:
        with self._lock:
            proc, self._proc = self._proc, None
            self.model_id, self.mode = "", ""
            if proc and proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(8)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait(5)

    # -- chat ----------------------------------------------------------------
    def stream(self, messages: list[dict], max_tokens: int = 1024, temperature: float = 0.2,
               schema: dict | None = None) -> Iterator[dict]:
        """Yields {"type": "delta", "text"} and finally {"type": "usage", ...}."""
        if not self.running():
            raise AIError("model_not_running")
        body = {"messages": messages, "stream": True, "max_tokens": max_tokens, "temperature": temperature,
                "chat_template_kwargs": {"enable_thinking": False},
                "stream_options": {"include_usage": True}, "timings_per_token": False}
        if schema:
            body["response_format"] = {"type": "json_schema", "json_schema": {"name": "result", "schema": schema}}
        usage: dict = {"type": "usage"}
        started = time.perf_counter()
        first = None
        try:
            with client(1800) as http, http.stream("POST", self._url + "/v1/chat/completions", json=body,
                                                   headers={"Authorization": f"Bearer {self._key}"}) as resp:
                if resp.status_code != 200:
                    text = resp.read().decode("utf-8", "replace")
                    raise AIError("too_long" if "context" in text.lower() else "model_error", status=resp.status_code)
                for line in resp.iter_lines():
                    if not line.startswith("data: ") or line == "data: [DONE]":
                        continue
                    data = json.loads(line[6:])
                    for choice in data.get("choices") or []:
                        text = (choice.get("delta") or {}).get("content")
                        if text:
                            first = first or time.perf_counter()
                            yield {"type": "delta", "text": text}
                        if choice.get("finish_reason"):
                            usage["finish"] = choice["finish_reason"]
                    if data.get("timings"):
                        usage["tps"] = round(data["timings"].get("predicted_per_second") or 0, 1)
                        usage["prompt_tps"] = round(data["timings"].get("prompt_per_second") or 0, 1)
                    if data.get("usage"):
                        usage["prompt_tokens"] = data["usage"].get("prompt_tokens")
                        usage["completion_tokens"] = data["usage"].get("completion_tokens")
        except (httpx.HTTPError, ValueError) as exc:
            raise AIError("model_crashed", model=self.model_id) from exc
        usage["seconds"] = round(time.perf_counter() - started, 1)
        usage["first_seconds"] = round((first or time.perf_counter()) - started, 1)
        yield usage
