"""One look at one address: does it answer, how fast, and what does it say about itself?

The rules (five redirects, a cap on the body, one deadline for everything, a certificate is read even when it is not accepted) come from the
author's earlier project PulseWatch (github.com/yirenqiao/1219, Java). Only plain requests are possible: GET without own headers, or opening
a port and closing it again. Nothing is ever sent that could change something on the other side.
"""
from __future__ import annotations

import html
import http.client
import ipaddress
import json
import re
import socket
import ssl
import time
from dataclasses import dataclass, field
from urllib.parse import quote, urljoin, urlsplit

from cryptography import x509

from ai_core import sensitivity
from ai_core.errors import AIError

MAX_BODY, MAX_HOPS = 256 * 1024, 5
SAFE = "/%:@!$&'()*+,;=~-._?"
SYMPTOMS = ("connect_failed", "timeout", "slow", "http_5xx", "http_4xx", "tls_error", "dns_failed", "keyword_missing", "beat_missing", "bad_response")


@dataclass
class Result:
    status: str          # up, slow, down
    symptom: str = ""
    ms: int = 0
    code: int = 0
    text: str = ""          # what the other side said about its trouble, without secrets
    cert: float = 0.0          # end of validity, seconds since 1970
    facts: dict = field(default_factory=dict)          # version, disk, traffic, if the page tells them


def place(address: str) -> str:
    """this_pc, inside (own network), outside; refuses addresses that are no place to look at."""
    ip = ipaddress.ip_address(address.split("%")[0])
    ip = getattr(ip, "ipv4_mapped", None) or ip
    if ip.is_loopback:
        return "this_pc"
    if ip.is_link_local or ip.is_multicast or ip.is_unspecified or ip.is_reserved:          # among them the address where clouds hand out their keys
        raise AIError("address_refused")
    return "inside" if ip.is_private else "outside"


def resolve(host: str, port: int) -> str:
    """The address that is then really used: looked up once, so that the answer cannot change between the test and the connection."""
    found = [x[4][0] for x in socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)]
    for a in found:
        place(a)
    return found[0]


def split(kind: str, target: str) -> tuple[str, int]:
    """Host and port of a target, or an error that says what is wrong."""
    try:
        if kind == "http":
            u = urlsplit(target)
            if u.scheme not in ("http", "https") or not u.hostname or u.username or u.password or re.search(r"[\s\x00-\x1f]", target):
                raise ValueError
            return u.hostname, u.port or (443 if u.scheme == "https" else 80)
        u = urlsplit("//" + target)
        if not u.hostname or not u.port or u.path or u.username:
            raise ValueError
        return u.hostname, u.port
    except ValueError as exc:
        raise AIError("bad_target") from exc


def clean(text: str, limit: int = 200) -> str:
    """An error message as evidence: without markup, control characters, passwords and personal data."""
    text = html.unescape(re.sub(r"(?s)<(script|style).*?</\1>|<[^>]+>", " ", text))
    text = " ".join("".join(c if c.isprintable() else " " for c in text).split())[:2000]
    text = re.sub(r"(?i)((?:password|passwd|pwd|secret|token|api_?key)[\"']?\s*[=:]\s*[\"']?)[^\s\"',;&]+|(://[^:/\s]+:)[^@/\s]+(?=@)", lambda m: (m[1] or m[2]) + "****", text)
    return sensitivity.mask(text)[0][:limit]


def _said(body: bytes, kind: str, bad: bool) -> tuple[str, dict]:
    """What a page says about itself. A JSON answer may carry version, disk_used_percent and requests_per_minute."""
    raw, facts = body.decode("utf-8", "replace"), {}
    data = None
    if "json" in kind or raw.lstrip()[:1] == "{":
        try:
            data = json.loads(raw)
        except ValueError:
            pass
    if isinstance(data, dict):
        if isinstance(data.get("version"), (str, int, float)):
            facts["version"] = clean(str(data["version"]), 60)
        for name, key in (("disk", "disk_used_percent"), ("traffic", "requests_per_minute")):
            v = data.get(key)
            if isinstance(v, (int, float)) and not isinstance(v, bool) and 0 <= v < 1e9:
                facts[name] = float(v)
        words = next((data[k] for k in ("error", "message", "detail", "reason") if isinstance(data.get(k), str)), "")
        return clean(words) if bad else "", facts
    return clean(raw) if bad else "", facts


def _end_of(der: bytes) -> float:
    return x509.load_der_x509_certificate(der).not_valid_after_utc.timestamp()


def _cert_anyway(ip: str, port: int, host: str, left: float) -> float:
    """The certificate was not accepted. Until when would it have been valid? Nothing but the handshake is done here."""
    ctx = ssl.create_default_context()
    ctx.check_hostname, ctx.verify_mode = False, ssl.CERT_NONE
    try:
        with socket.create_connection((ip, port), timeout=max(.5, left)) as raw, ctx.wrap_socket(raw, server_hostname=host) as s:
            return _end_of(s.getpeercert(binary_form=True))
    except (OSError, ValueError):
        return 0.0


def look(kind: str, target: str, timeout: float = 10, slow_ms: int = 0, keyword: str = "", ca: str = "") -> Result:
    start = time.perf_counter()

    def ms() -> int:
        return round((time.perf_counter() - start) * 1000)

    def left() -> float:
        rest = timeout - (time.perf_counter() - start)
        if rest <= 0:
            raise TimeoutError
        return rest

    cert, code = 0.0, 0
    try:
        host, port = split(kind, target)
        if kind == "tcp":
            with socket.create_connection((resolve(host, port), port), timeout=left()):
                pass
            return Result("slow", "slow", ms()) if slow_ms and ms() > slow_ms else Result("up", ms=ms())
        url = target
        for hop in range(MAX_HOPS + 1):
            u = urlsplit(url)
            host, port = split("http", url)
            ip = resolve(host, port)
            sock = socket.create_connection((ip, port), timeout=left())
            try:
                if u.scheme == "https":
                    ctx = ssl.create_default_context(cafile=ca or None)
                    sock.settimeout(left())
                    try:
                        sock = ctx.wrap_socket(sock, server_hostname=host)
                    except ssl.SSLCertVerificationError as exc:
                        return Result("down", "tls_error", ms(), text=clean(exc.verify_message or "certificate not accepted"), cert=_cert_anyway(ip, port, host, 3))
                    if hop == 0:
                        cert = _end_of(sock.getpeercert(binary_form=True))
                sock.settimeout(left())
                path = quote(u.path or "/", safe=SAFE.rstrip("?")) + (f"?{quote(u.query, safe=SAFE)}" if u.query else "")
                sock.sendall(f"GET {path} HTTP/1.1\r\nHost: {u.netloc.encode('idna').decode()}\r\nUser-Agent: PulseWatch/0.1\r\nAccept: */*\r\nAccept-Encoding: identity\r\nConnection: close\r\n\r\n".encode("ascii"))
                reply = http.client.HTTPResponse(sock, method="GET")
                reply.begin()
                code = reply.status
                if code in (301, 302, 303, 307, 308) and reply.getheader("location"):
                    url = urljoin(url, reply.getheader("location"))
                    continue
                body = b""
                while len(body) < MAX_BODY:
                    sock.settimeout(left())
                    part = reply.read1(min(16384, MAX_BODY - len(body)))
                    if not part:
                        break
                    body += part
            finally:
                sock.close()
            took = ms()
            words, facts = _said(body, reply.getheader("content-type") or "", code >= 400)
            if code >= 400:
                return Result("down", "http_5xx" if code >= 500 else "http_4xx", took, code, words, cert, facts)
            if keyword and keyword not in body.decode("utf-8", "replace"):
                return Result("down", "keyword_missing", took, code, "", cert, facts)
            slow = bool(slow_ms and took > slow_ms)
            return Result("slow" if slow else "up", "slow" if slow else "", took, code, "", cert, facts)
        return Result("down", "bad_response", ms(), code, "too many redirects", cert)
    except AIError as exc:
        return Result("down", "bad_response", ms(), code, exc.code, cert)
    except socket.gaierror:
        return Result("down", "dns_failed", ms())
    except TimeoutError:
        return Result("down", "timeout", ms(), code, "", cert)
    except ssl.SSLError as exc:
        return Result("down", "tls_error", ms(), code, clean(exc.reason or "TLS"), cert)
    except ConnectionRefusedError:
        return Result("down", "connect_failed", ms(), text="connection refused")
    except http.client.HTTPException as exc:
        return Result("down", "bad_response", ms(), code, type(exc).__name__, cert)
    except OSError as exc:
        return Result("down", "connect_failed", ms(), code, clean(exc.strerror or "connection failed"), cert)
    except ValueError:          # a certificate that cannot be read, a header that is none
        return Result("down", "bad_response", ms(), code, "", cert)
