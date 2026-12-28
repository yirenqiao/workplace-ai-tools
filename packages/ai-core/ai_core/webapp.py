"""What every app needs around its own functions: pages, texts, start from the command line."""
from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import urllib.request
import webbrowser
from collections.abc import Callable
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import i18n
from .core import Core
from .server import create_router, install

PAGE_HEADERS = {"Cache-Control": "no-cache", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; "
                                           "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"}


def ui_dir(here: Path) -> Path:
    """The shared screens: next to the app in the Windows package, in packages/ui in the repository."""
    for path in (here / "ui", *(p / "packages" / "ui" for p in here.parents)):
        if (path / "core.js").is_file():
            return path
    raise RuntimeError("packages/ui is missing")


def dress(app: FastAPI, core: Core, here: Path, locales: Path | None = None) -> None:
    """Adds the protection, the ai-core interface, the texts and the pages to an app."""
    locales = locales or here / "locales"
    install(app)
    app.include_router(create_router(core))

    @app.get("/api/languages")
    def languages():
        return i18n.languages(locales)

    @app.get("/api/locale/{lang}")
    def locale(lang: str):
        return i18n.bundle(lang, locales)

    @app.get("/")
    def index():
        return FileResponse(here / "static" / "index.html", headers=PAGE_HEADERS)

    app.mount("/ui", StaticFiles(directory=ui_dir(here)), name="ui")
    app.mount("/static", StaticFiles(directory=here / "static"), name="static")


def _in_use(port: int) -> bool:
    with socket.socket() as s:
        s.settimeout(1)
        return s.connect_ex(("127.0.0.1", port)) == 0


def main(name: str, module: str, port: int, create_app: Callable[[], FastAPI]) -> None:
    parser = argparse.ArgumentParser(prog=module)
    parser.add_argument("--port", type=int, default=port)
    parser.add_argument("--no-browser", action="store_true")
    args = parser.parse_args()
    for stream in (sys.stdout, sys.stderr):
        if stream and hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")

    url = f"http://127.0.0.1:{args.port}/"
    if _in_use(args.port):
        try:
            opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
            mine = f"<title>{name}</title>".encode() in opener.open(url, timeout=3).read(4000)
        except OSError:
            mine = False
        if mine:
            print(f"{name} is already running: {url}")
            if not args.no_browser:
                webbrowser.open(url)
            return
        print(f"Another program uses port {args.port}. Choose another number, for example --port {args.port + 1000}.")
        raise SystemExit(1)

    os.environ["GENBA_PORT"] = str(args.port)
    import uvicorn
    app = create_app()
    print(f"\n  {name} is running\n  {url}\n\n  To stop it, close this window or press Ctrl+C.\n", flush=True)
    if not args.no_browser:
        threading.Timer(1.0, webbrowser.open, (url,)).start()
    uvicorn.run(app, host="127.0.0.1", port=args.port, log_level="warning")
