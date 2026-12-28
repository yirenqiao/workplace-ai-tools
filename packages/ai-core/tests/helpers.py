"""Shared by the tests of ai-core and of the apps."""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

FAKE_LLAMA = str(Path(__file__).with_name("fake_llama_server.py"))


def until(page, question: str, arg=None, timeout: float = 15) -> None:
    """Asks the page again and again. Playwright's own wait_for_function needs eval, which these pages forbid: it fails as soon as the first answer is no."""
    end = time.monotonic() + timeout
    while not page.evaluate(question, arg):
        assert time.monotonic() < end, question
        page.wait_for_timeout(80)


class FakeAPI:
    """A commercial API on this PC. Keeps every byte it receives, so the tests can search it."""

    def __init__(self):
        self.requests: list[dict] = []
        self.status = 200
        self.reply = "外部モデルの返事です。"
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_):
                pass

            def reply(self, code, data, kind="application/json"):
                self.send_response(code)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                outer.requests.append({"path": self.path, "raw": "", "headers": dict(self.headers)})
                self.reply(outer.status, json.dumps({"object": "list", "data": [{"id": "fake-1", "object": "model"}]}).encode())

            def do_POST(self):
                raw = self.rfile.read(int(self.headers["Content-Length"])).decode()
                outer.requests.append({"path": self.path, "raw": json.dumps(json.loads(raw), ensure_ascii=False),
                                       "headers": dict(self.headers)})
                if outer.status != 200:
                    self.reply(outer.status, b'{"error":{"type":"error","message":"no"}}')
                elif "messages" in self.path:
                    self.reply(200, outer.anthropic(), "text/event-stream")
                else:
                    self.reply(200, outer.openai(), "text/event-stream")

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def openai(self) -> bytes:
        base = {"id": "x", "object": "chat.completion.chunk", "created": 1, "model": "fake-1"}
        chunks = [{**base, "choices": [{"index": 0, "delta": {"content": self.reply}, "finish_reason": None}]},
                  {**base, "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}]
        return "".join(f"data: {json.dumps(c)}\n\n" for c in chunks).encode() + b"data: [DONE]\n\n"

    def anthropic(self) -> bytes:
        events = [
            {"type": "message_start", "message": {"id": "m", "type": "message", "role": "assistant", "model": "fake", "content": [],
                                                  "stop_reason": None, "stop_sequence": None, "usage": {"input_tokens": 5, "output_tokens": 1}}},
            {"type": "content_block_start", "index": 0, "content_block": {"type": "text", "text": ""}},
            {"type": "content_block_delta", "index": 0, "delta": {"type": "text_delta", "text": self.reply}},
            {"type": "content_block_stop", "index": 0},
            {"type": "message_delta", "delta": {"stop_reason": "end_turn", "stop_sequence": None}, "usage": {"output_tokens": 9}},
            {"type": "message_stop"}]
        return "".join(f"event: {e['type']}\ndata: {json.dumps(e)}\n\n" for e in events).encode()

    @property
    def sent(self) -> str:
        return "\n".join(r["raw"] for r in self.requests)


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch):
    """Every test gets an empty data folder, no key store of the real PC and no proxy for 127.0.0.1."""
    from ai_core import hardware, keys
    monkeypatch.setenv("GENBA_AI_HOME", str(tmp_path / "home"))
    monkeypatch.delenv("GENBA_AI_MODELS", raising=False)
    monkeypatch.setenv("NO_PROXY", "127.0.0.1,localhost")
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    monkeypatch.setattr(keys, "_keyring", lambda: None)
    monkeypatch.setattr(keys, "_memory", {})
    monkeypatch.setattr(hardware, "llmfit_json", lambda *a: {})
    return tmp_path / "home"


@pytest.fixture
def api():
    fake = FakeAPI()
    yield fake
    fake.server.shutdown()
    fake.server.server_close()


def _empty_file(path: Path, size: int, share: bool = sys.platform == "win32") -> None:
    """A file of this size without content. Linux and macOS store the holes for nothing. Windows really fills the disk, so there
    it exists only once and every test gets a hard link to it."""
    if share:
        kept = Path(tempfile.gettempdir()) / f"genba-test-model-{size}"
        if not kept.exists():
            own = kept.with_name(f"{kept.name}-{os.getpid()}")
            own.touch()
            if sys.platform == "win32":     # asks for holes, so that nothing big stays behind in the folder for temporary files
                subprocess.run(["fsutil", "sparse", "setflag", str(own)], capture_output=True, check=False)
            with open(own, "r+b") as handle:
                handle.truncate(size)
            try:
                own.rename(kept)
            except OSError:         # another worker was faster
                own.unlink(missing_ok=True)
        path.unlink(missing_ok=True)
        os.link(kept, path)
        return
    with open(path, "wb") as handle:
        handle.truncate(size)


@pytest.fixture
def model(monkeypatch):
    """Pretends that a model is downloaded (an empty file of the right size) and uses the stand-in server."""
    from ai_core import catalog
    monkeypatch.setenv("LLAMA_SERVER", FAKE_LLAMA)
    monkeypatch.setattr("psutil.virtual_memory", lambda: type("M", (), {"available": 64 * 1024 ** 3, "total": 64 * 1024 ** 3})())

    def install(model_id="qwen3.5-2b"):
        item = catalog.get(model_id)
        for f in item["files"]:
            _empty_file(catalog.models_dir() / f["name"], f["size"])
        return model_id
    return install


# ---------------------------------------------------------------- browser tests: typing while a save is under way
SLOW_SAVES = """{ const real = window.fetch; window.puts = []; window.delay = 0;
  window.fetch = async (url, o) => { if (o?.method === "PUT") { window.puts.push(JSON.parse(o.body)); await new Promise((r) => setTimeout(r, window.delay)); } return real(url, o); }; }"""


def start_without_ai(page, server, delay=500):
    """Opens the app without AI, on a PC where every save takes a moment."""
    import re
    page.add_init_script(SLOW_SAVES)
    page.goto(server)
    page.get_by_role("button", name=re.compile("Start without AI|AIなし")).first.click(timeout=60000)
    page.locator(".nav").wait_for()
    page.evaluate(f"puts.length = 0, delay = {delay}")


def type_date(page, field, year, month, day, rest="") -> None:
    """Key by key, as a person types it. Which part comes first depends on the language of the browser."""
    page.evaluate("() => { const x = document.createElement('input'); x.type = 'date'; x.id = 'probe'; x.value = '2026-01-01'; document.body.append(x); x.focus(); }")
    page.keyboard.type("3")
    got = page.evaluate("() => { const v = probe.value; probe.remove(); return v; }")
    field.focus()
    page.keyboard.type((f"{year}{month:02d}{day:02d}" if not got.startswith("2026") else f"{day:02d}{month:02d}{year}" if got.endswith("-03") else f"{month:02d}{day:02d}{year}") + rest, delay=60)
