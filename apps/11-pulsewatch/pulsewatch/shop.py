"""A small shop to try things on: four real servers on this PC, which can really be stopped, slowed down and broken.

Nothing here is a painted picture. The web server really asks the database, really reads its settings, really writes its log into a folder
with a limited size and really shows a certificate that ends. The company is invented.
"""
from __future__ import annotations

import datetime as dt
import http.client
import ipaddress
import json
import shutil
import socket
import socketserver
import ssl
import sys
import threading
import time
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import NameOID

PORTS = {"web": 18775, "db": 18776, "stock": 18777}
DISK = 6 * 1024 ** 2          # the "disk" of the shop: a folder that may not grow beyond this
SCENES = ("deploy", "config", "cert", "disk", "traffic", "partner", "stop", "slow")
GOOD = "2.4.0"
_local = threading.local()


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"          # on Windows this would let two programs share a port
    request_queue_size = 128
    context = None

    def finish_request(self, request, client_address):
        if self.context:          # the handshake happens in the thread of the visitor, so that nobody holds up the others
            request.settimeout(5)
            try:
                request = self.context.wrap_socket(request, server_side=True)
            except OSError:
                return
        super().finish_request(request, client_address)
        if self.context:
            try:
                request.close()
            except OSError:
                pass

    def handle_error(self, request, client_address):
        pass


class _Port(socketserver.ThreadingTCPServer):
    daemon_threads = True
    allow_reuse_address = sys.platform != "win32"          # on Windows this would let two programs share a port

    def handle_error(self, request, client_address):
        pass


def _bind(make, wanted: int):
    try:
        return make(("127.0.0.1", wanted))
    except OSError:          # somebody else has this port
        return make(("127.0.0.1", 0))


class Shop:
    def __init__(self, folder: Path, beat=None):
        self.folder, self.beat = folder, beat or (lambda: None)
        self.settings_file, self.log_dir = folder / "settings.json", folder / "log"
        self.ca_file = str(folder / "ca.pem")
        self.lock, self.servers, self.ports = threading.RLock(), {}, dict(PORTS)
        self.version, self.drag = GOOD, 0.0
        self.workers = threading.BoundedSemaphore(4)
        self.hits: deque[float] = deque(maxlen=20000)
        self.running, self.crowd, self.scene, self.busy = False, threading.Event(), "", False
        self._stop, self._turn = threading.Event(), 0
        self._bytes = 0

    # -- life ----------------------------------------------------------------------------------------------------------
    def start(self) -> None:
        with self.lock:
            if self.running:
                return
            shutil.rmtree(self.folder, ignore_errors=True)
            self.log_dir.mkdir(parents=True, exist_ok=True)
            self._stop = threading.Event()
            self._authority()
            self._put_right()
            self.running = True
            for work in (self._visitor, self._job):
                threading.Thread(target=work, args=(self._stop,), daemon=True).start()

    def close(self) -> None:
        with self.lock:
            self.running = False
            self._stop.set()
            self.crowd.clear()
            self._turn += 1
            for name in list(self.servers):
                self._down(name)

    def address(self, name: str) -> str:
        return {"web": f"https://127.0.0.1:{self.ports['web']}/health", "stock": f"http://127.0.0.1:{self.ports['stock']}/health"}.get(name, f"127.0.0.1:{self.ports.get(name, 0)}")

    def settings(self) -> dict:
        try:
            return json.loads(self.settings_file.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def _write(self, **changes) -> None:
        data = self.settings() | changes
        tmp = self.settings_file.with_suffix(".tmp")
        tmp.write_text(json.dumps({k: v for k, v in data.items() if v is not None}, ensure_ascii=False, indent=1), encoding="utf-8")
        for _ in range(20):
            try:
                tmp.replace(self.settings_file)
                return
            except PermissionError:          # Windows: somebody is reading it at this moment
                time.sleep(.02)
        self.settings_file.write_text(tmp.read_text(encoding="utf-8"), encoding="utf-8")

    # -- servers ---------------------------------------------------------------------------------------------------------
    def _up(self, name: str) -> None:
        if name in self.servers:
            return
        s = _bind(lambda a: {"web": lambda: _Server(a, self._web()), "stock": lambda: _Server(a, self._stock()), "db": lambda: _Port(a, self._db())}[name](), self.ports[name])
        self.ports[name] = s.server_address[1]
        if name == "web":
            s.context = self.context
        threading.Thread(target=s.serve_forever, kwargs={"poll_interval": .1}, daemon=True).start()
        self.servers[name] = s

    def _down(self, name: str) -> None:
        s = self.servers.pop(name, None)
        if s:
            s.shutdown()
            s.server_close()

    def _db(shop):
        class Handler(socketserver.StreamRequestHandler):
            timeout = 3

            def handle(self):
                if self.rfile.readline(100).strip() == b"PING":
                    self.wfile.write(b"PONG\n")
        return Handler

    def _stock(shop):
        class Handler(BaseHTTPRequestHandler):
            timeout = 5

            def log_message(self, *_):
                pass

            def do_GET(self):
                _answer(self, 200, {"status": "ok", "version": "1.8.2"})
        return Handler

    def _web(shop):
        class Handler(BaseHTTPRequestHandler):
            timeout = 8

            def log_message(self, *_):
                pass

            def do_GET(self):
                shop.hits.append(time.monotonic())
                about = {"version": shop.version, "disk_used_percent": shop.used(), "requests_per_minute": shop.traffic()}
                if not shop.workers.acquire(timeout=6):
                    _answer(self, 503, {"error": "all workers are busy", **about})
                    return
                try:
                    time.sleep(.09 + shop.drag)
                    error = shop.order()
                finally:
                    shop.workers.release()
                _answer(self, 500 if error else 200, ({"error": error} if error else {"status": "ok"}) | about)
        return Handler

    def order(self) -> str:
        """What the web server does for every visitor. Returns what went wrong."""
        s = self.settings()
        try:
            with socket.create_connection(("127.0.0.1", int(s.get("db_port", 0))), timeout=2) as c:
                c.sendall(b"PING\n")
                if c.recv(10) != b"PONG\n":
                    return "database gave no answer"
        except (OSError, ValueError, OverflowError):
            return f"database connection failed: port {s.get('db_port')} refused"
        c = http.client.HTTPConnection("127.0.0.1", self.ports["stock"], timeout=2)
        try:
            c.request("GET", "/health")
            c.getresponse().read()
        except (OSError, http.client.HTTPException):
            return "stock API: connection refused"
        finally:
            c.close()
        if self.version == "2.4.1" and "vat_table" not in s:          # the new version needs a setting that nobody has made
            return "KeyError: 'vat_table' (order.py, version 2.4.1)"
        return self.log("GET /order 200")

    def log(self, line: str, size: int = 0) -> str:
        data = (f"{dt.datetime.now().isoformat(timespec='seconds')} {line}\n").encode() + b"." * size
        with self.lock:
            if self._bytes + len(data) > DISK:
                return "OSError: [Errno 28] No space left on device: 'log/access.log'"
            with open(self.log_dir / "access.log", "ab") as f:
                f.write(data)
            self._bytes += len(data)
        return ""

    def used(self) -> float:
        return round(self._bytes / DISK * 100, 1)

    def traffic(self) -> int:
        now = time.monotonic()
        return sum(1 for t in list(self.hits)[-3000:] if now - t < 6) * 10

    # -- certificate --------------------------------------------------------------------------------------------------------
    def _authority(self) -> None:
        self._ca_key, now = ec.generate_private_key(ec.SECP256R1()), dt.datetime.now(dt.timezone.utc)
        self._ca_name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "PulseWatch demo")])
        usage = x509.KeyUsage(True, False, False, False, False, True, True, False, False)
        ca = (x509.CertificateBuilder().subject_name(self._ca_name).issuer_name(self._ca_name).public_key(self._ca_key.public_key()).serial_number(x509.random_serial_number())
              .not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(days=3650)).add_extension(x509.BasicConstraints(True, None), True).add_extension(usage, True)
              .add_extension(x509.SubjectKeyIdentifier.from_public_key(self._ca_key.public_key()), False).sign(self._ca_key, hashes.SHA256()))
        Path(self.ca_file).write_bytes(ca.public_bytes(serialization.Encoding.PEM))

    def _certificate(self, seconds: float) -> None:
        """A new certificate for the web server that ends after so many seconds."""
        key, now = ec.generate_private_key(ec.SECP256R1()), dt.datetime.now(dt.timezone.utc)
        c = (x509.CertificateBuilder().subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "shop.brackenmoor.example")])).issuer_name(self._ca_name).public_key(key.public_key())
             .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(days=1)).not_valid_after(now + dt.timedelta(seconds=seconds))
             .add_extension(x509.SubjectAlternativeName([x509.IPAddress(ipaddress.ip_address("127.0.0.1"))]), False).add_extension(x509.BasicConstraints(False, None), True)
             .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(self._ca_key.public_key()), False).sign(self._ca_key, hashes.SHA256()))
        pem = self.folder / "web.pem"
        pem.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()) + c.public_bytes(serialization.Encoding.PEM))
        self.context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        self.context.load_cert_chain(pem)
        if "web" in self.servers:
            self.servers["web"].context = self.context

    # -- visitors ------------------------------------------------------------------------------------------------------------
    def _visit(self) -> None:
        ctx = ssl.create_default_context(cafile=self.ca_file)
        c = http.client.HTTPSConnection("127.0.0.1", self.ports["web"], timeout=8, context=ctx)
        try:
            c.request("GET", "/order")
            c.getresponse().read()
        except (OSError, http.client.HTTPException):
            pass
        finally:
            c.close()

    def _visitor(self, stop: threading.Event) -> None:
        while not stop.wait(2.5):
            self._visit()

    def _crowd(self, turn: int) -> None:
        while self.running and turn == self._turn and self.crowd.is_set():
            self._visit()

    def _job(self, stop: threading.Event) -> None:
        """Adds up the orders every ten seconds and reports when it is done. Without the database or room on the disk it cannot."""
        while True:
            try:
                socket.create_connection(("127.0.0.1", self.ports["db"]), timeout=2).close()
                if not self.log("sum of orders"):
                    self.beat()
            except OSError:
                pass
            if stop.wait(10):
                return

    # -- what the buttons do ----------------------------------------------------------------------------------------------------
    def _put_right(self) -> None:
        self.crowd.clear()
        self.drag, self.version = 0.0, GOOD
        with self.lock:
            (self.log_dir / "access.log").write_bytes(b"." * int(DISK * .62))
            self._bytes = int(DISK * .62)
        for name in ("db", "stock"):
            self._up(name)
        want = {"db_port": self.ports["db"], "workers": 4, "mail_from": "orders@brackenmoor.example", "banner": "winter", "db_password": "demo-only", "vat_table": None}
        have = self.settings()
        if any(have.get(k) != v for k, v in want.items() if k != "vat_table"):
            self._write(**want)
        if not hasattr(self, "context") or self._ends < time.time() + 86400:
            self._ends = time.time() + 90 * 86400
            self._certificate(90 * 86400)
        self._up("web")

    def restore(self) -> None:
        with self.lock:
            self._turn += 1
            self.scene, self.busy = "", False
            self._put_right()

    def play(self, scene: str, pace: float = 1.0) -> None:
        """Lets something go wrong. Harmless changes happen around it, as in real life."""
        with self.lock:
            self._turn += 1
            turn = self._turn
            if self.scene:
                self._put_right()
            self.scene, self.busy = scene, True
        threading.Thread(target=self._scene, args=(scene, turn, pace), daemon=True).start()

    def _scene(self, scene: str, turn: int, pace: float) -> None:
        def go(seconds: float, what) -> bool:
            time.sleep(seconds * pace)
            with self.lock:
                if turn != self._turn or not self.running:
                    return False
                what()
                return True

        def set_version(v: str) -> None:
            self.version = v

        def fill(share: float) -> None:
            self.log("debug output", max(0, int(DISK * share) - self._bytes - 100))

        def crowd() -> None:
            self.crowd.set()
            for _ in range(60):
                threading.Thread(target=self._crowd, args=(turn,), daemon=True).start()

        def ending() -> None:
            self._ends = time.time() + 9 * pace
            self._certificate(9 * pace)
        steps = {
            "deploy": [(0, lambda: self._write(banner="spring")), (5, lambda: set_version("2.4.1"))],
            "config": [(0, lambda: set_version("2.4.0-1")), (5, lambda: self._write(db_port=self.ports["db"] + 1000))],
            "cert": [(0, ending), (4, lambda: self._write(banner="spring"))],
            "disk": [(0, lambda: fill(.83)), (4, lambda: fill(.92)), (3, lambda: set_version("2.4.0-1")), (3, lambda: fill(1.0)), (0, lambda: self.log("x", DISK))],
            "traffic": [(0, lambda: self._write(mail_from="sales@brackenmoor.example")), (5, crowd)],
            "partner": [(0, lambda: self._down("stock"))],
            "stop": [(0, lambda: self._down("web"))],
            "slow": [(0, lambda: setattr(self, "drag", 1.6))],
        }[scene]
        for wait, what in steps:
            if not go(wait, what):
                return
        if scene == "disk":
            with self.lock:
                if turn == self._turn:
                    self._bytes = DISK          # what is left would not hold a single line
        self.busy = False


def _answer(h: BaseHTTPRequestHandler, code: int, data: dict) -> None:
    raw = json.dumps(data).encode()
    try:
        h.send_response(code)
        h.send_header("Content-Type", "application/json")
        h.send_header("Content-Length", str(len(raw)))
        h.send_header("Connection", "close")
        h.end_headers()
        h.wfile.write(raw)
    except OSError:
        pass


__all__ = ["SCENES", "Shop"]
