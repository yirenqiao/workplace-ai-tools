"""Reads log files of different makers and turns every line into the same kind of event.

The parser for web logs (combined, JSON, broken lines, time zones, addresses) comes from the author's earlier project LogSentinel.
New here: IIS, Linux logins, Windows events (XML, the CSV of the event viewer, .evtx through Windows itself), FortiGate and OpenVPN.
Nothing in a log is trusted: it is text that an attacker may have written.
"""
from __future__ import annotations

import bz2
import csv
import gzip
import io
import ipaddress
import json
import lzma
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
import zlib
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from ai_core.errors import AIError

MAX_FILE = 200 * 1024 ** 2          # unpacked
MAX_LINES = 1_500_000
MAX_LINE = 64 * 1024
JST = timezone(timedelta(hours=9))
KINDS = ("web", "iis", "linux", "windows", "fortigate", "openvpn")


@dataclass(slots=True)
class Event:
    file: int
    line: int
    time: datetime
    kind: str                       # web, login, vpn, windows
    what: str                       # request, login_ok, login_fail, logout, sudo, ...
    host: str = ""
    ip: str = ""
    user: str = ""
    data: dict = field(default_factory=dict)


@dataclass
class Source:
    """One file: what it is, how much of it could be read, from when to when."""
    name: str
    format: str = ""
    lines: int = 0
    events: int = 0
    skipped: int = 0                # known kind of line without meaning for security
    unread: int = 0                 # lines that do not fit the format
    long: int = 0
    first: datetime | None = None
    last: datetime | None = None
    samples: list = field(default_factory=list)          # the first unreadable line numbers
    clock: str = "own"              # own = the lines carry their time zone, set = the zone was assumed
    year: str = "own"
    gaps: list = field(default_factory=list)


# ---------------------------------------------------------------- opening
def unpack(raw: bytes) -> bytes:
    """gzip, bzip2 and xz are recognised by their first bytes. A small file that unpacks to something huge is refused."""
    for magic, make in ((b"\x1f\x8b", lambda: gzip.GzipFile(fileobj=io.BytesIO(raw))), (b"BZh", lambda: bz2.BZ2File(io.BytesIO(raw))), (b"\xfd7zXZ\x00", lambda: lzma.LZMAFile(io.BytesIO(raw)))):
        if raw.startswith(magic):
            try:
                with make() as f:
                    out = f.read(MAX_FILE + 1)
            except (OSError, EOFError, zlib.error, lzma.LZMAError) as exc:
                raise AIError("log_broken") from exc
            if len(out) > MAX_FILE:
                raise AIError("log_too_big", mb=MAX_FILE // 1024 ** 2)
            return out
    if len(raw) > MAX_FILE:
        raise AIError("log_too_big", mb=MAX_FILE // 1024 ** 2)
    return raw


def text_of(raw: bytes) -> str:
    if raw[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return raw.decode("utf-16", "replace")
    if raw[:3] == b"\xef\xbb\xbf":
        return raw[3:].decode("utf-8", "replace")
    head = raw[:200_000]
    try:
        head.decode("utf-8")
    except UnicodeDecodeError as exc:
        if exc.start < len(head) - 4:          # not just a letter that was cut in the middle
            try:
                return raw.decode("cp932")
            except UnicodeDecodeError:
                pass
    return raw.decode("utf-8", "replace")


def evtx_to_xml(raw: bytes) -> str:
    """The binary format of the event viewer is read by Windows itself: wevtutil is part of every Windows."""
    if sys.platform != "win32":
        raise AIError("evtx_only_windows")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "log.evtx"
        path.write_bytes(raw)
        return wevtutil("qe", str(path), "/lf:true", "/f:xml")


def wevtutil(*args: str) -> str:
    try:
        r = subprocess.run(["wevtutil", *args], capture_output=True, timeout=300, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise AIError("evtx_failed") from exc
    if r.returncode:
        said = r.stdout + r.stderr
        raise AIError("evtx_denied" if b"5" in re.findall(rb"\b\d+\b", said)[:1] or b"denied" in said.lower() else "evtx_failed")
    for name in ("utf-8", "cp932"):
        try:
            return r.stdout.decode(name)
        except UnicodeDecodeError:
            continue
    return r.stdout.decode("utf-8", "replace")


# ---------------------------------------------------------------- times and addresses
_CLF = re.compile(r"(\d{1,2})/([A-Za-z]{3})/(\d{4}):(\d{2}):(\d{2}):(\d{2})(?:[.,]\d+)?(?: ?([+-])(\d{2}):?(\d{2}))?$")
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_HOST = re.compile(r"[A-Za-z0-9](?:[A-Za-z0-9._-]{0,252})")


@lru_cache(maxsize=65536)
def address(raw: str) -> str:
    """The address in one writing, or "" if it is none. Host names stay as they are."""
    value = raw.strip()
    if value.startswith("["):
        value = value[1:].partition("]")[0]
    value = value.partition("%")[0]
    try:
        a = ipaddress.ip_address(value)
    except ValueError:
        host, sep, port = value.rpartition(":")
        if sep and port.isdigit() and host.count(".") == 3:
            return address(host)
        return value.lower() if _HOST.fullmatch(value) and not value.replace(".", "").isdigit() and value != "-" else ""
    if a.version == 6 and a.ipv4_mapped is not None:
        a = a.ipv4_mapped
    return str(a)


@lru_cache(maxsize=65536)
def is_inside(ip: str) -> bool:
    """An address of the own network (or of this machine)."""
    try:
        a = ipaddress.ip_address(ip)
    except ValueError:
        return False
    if a.is_loopback or a.is_link_local:
        return True
    return any(a in n for n in _PRIVATE if n.version == a.version)


_PRIVATE = tuple(ipaddress.ip_network(x) for x in ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16", "fc00::/7"))


def _sane(t: datetime) -> datetime:
    if not 1990 <= t.year <= 2100:
        raise ValueError("year")
    return t


def iso(text: str, zone: timezone) -> tuple[datetime, bool]:
    """(time, whether the text carried its own zone)"""
    text = text.strip().replace(",", ".").replace("/", "-")
    if text[-1:] in "Zz":
        text = text[:-1] + "+00:00"
    text = re.sub(r"\.(\d+)", lambda m: "." + (m[1] + "000000")[:6], text)
    text = re.sub(r"([+-]\d{2})(\d{2})$", r"\1:\2", text) if ":" in text else text
    m = re.match(r"(\d{4})-(\d{1,2})-(\d{1,2})[ T]+(\d{1,2}):(\d{2})(?::(\d{2}(?:\.\d+)?))?\s*([+-]\d{2}:\d{2})?$", text)
    if not m:
        raise ValueError(text)
    sec = float(m[6] or 0)
    t = datetime(int(m[1]), int(m[2]), int(m[3]), int(m[4]), int(m[5]), int(sec), int(round(sec % 1 * 1e6)) % 1_000_000)
    if m[7]:
        sign = -1 if m[7][0] == "-" else 1
        return _sane(t.replace(tzinfo=timezone(sign * timedelta(hours=int(m[7][1:3]), minutes=int(m[7][4:6]))))), True
    return _sane(t.replace(tzinfo=zone)), False


def _epoch(v: float) -> datetime:
    while v > 1e11:
        v /= 1e3
    return _sane(datetime.fromtimestamp(v, timezone.utc))


def _any_time(v, zone) -> tuple[datetime, bool]:
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return _epoch(float(v)), True
    m = _CLF.match(str(v).strip())
    if m:
        tz = timezone((-1 if m[7] == "-" else 1) * timedelta(hours=int(m[8]), minutes=int(m[9]))) if m[7] else zone
        return _sane(datetime(int(m[3]), MONTHS[m[2].lower()], int(m[1]), int(m[4]), int(m[5]), int(m[6]), tzinfo=tz)), bool(m[7])
    try:
        return iso(str(v), zone)
    except ValueError:
        return _epoch(float(v)), True


@lru_cache(maxsize=65536)
def _clf(text: str, zone: timezone) -> tuple[datetime, bool]:
    return _any_time(text, zone)


# ---------------------------------------------------------------- web servers
_Q = r'[^"\\]*(?:\\.[^"\\]*)*'
_WEB = re.compile(rf'(?P<prefix>[^\[\]]*?) \[(?P<ts>[^\]]+)\] "(?P<req>{_Q})" (?P<status>\d{{3}}) (?P<size>\d+|-)(?: "(?P<ref>{_Q})" "(?P<ua>{_Q})")?')
_WEB2 = re.compile(r'(?P<prefix>[^\[\]]*?) \[(?P<ts>[^\]]+)\] "(?P<req>[^"]*)" (?P<status>\d{3}) (?P<size>\d+|-)(?: "(?P<ref>[^"]*)" "(?P<ua>[^"]*)")?')
_VERB = re.compile(r"[A-Za-z]{1,24}")
_ALIAS = {"ip": ("remote_addr", "client_ip", "remote_ip", "clientip", "client", "ip", "remote_host", "src_ip"), "time": ("time_iso8601", "time_local", "ts", "time", "timestamp", "@timestamp", "msec", "date"), "method": ("method", "request_method", "verb", "http_method"),
          "target": ("request_uri", "uri", "url", "path", "request_path"), "query": ("args", "query_string", "query"), "status": ("status", "status_code", "response_status", "code"), "size": ("body_bytes_sent", "bytes_sent", "size", "bytes", "response_size"),
          "ua": ("http_user_agent", "user_agent", "useragent", "agent", "ua"), "ref": ("http_referer", "referer", "referrer"), "host": ("host", "server_name", "http_host", "vhost")}


def _split(request: str) -> tuple[str, str]:
    parts = request.split(" ")
    if len(parts) >= 2 and _VERB.fullmatch(parts[0]):
        return (parts[0].upper(), " ".join(parts[1:-1])) if len(parts) >= 3 and parts[-1][:5].upper() == "HTTP/" else (parts[0].upper(), " ".join(parts[1:]))
    return "-", request


def _pick(o: dict, key: str):
    return next((o[k] for k in _ALIAS[key] if o.get(k) not in (None, "")), None)


def _web_line(line: str, zone):
    if line.lstrip()[:1] == "{":
        try:
            o = json.loads(line)
        except ValueError:
            o = json.loads(re.sub(r"\\x([0-9a-fA-F]{2})", r"\\u00\1", line))
        req = o.get("request")
        if isinstance(req, dict):          # caddy
            head = {str(k).lower(): v[0] if isinstance(v, list) and v else v for k, v in (req.get("headers") or {}).items()}
            ip, method, target, ua, ref, host = req.get("client_ip") or req.get("remote_ip"), req.get("method"), req.get("uri"), head.get("user-agent"), head.get("referer"), req.get("host")
        else:
            ip, ua, ref, host = _pick(o, "ip"), _pick(o, "ua"), _pick(o, "ref"), _pick(o, "host")
            method, target = _split(req) if isinstance(req, str) and req else (_pick(o, "method"), _pick(o, "target"))
            q = _pick(o, "query")
            if isinstance(target, str) and isinstance(q, str) and q != "-" and "?" not in target:
                target = f"{target}?{q}"
        when, own = _any_time(_pick(o, "time"), zone)
        return str(ip), when, own, str(method or "-"), str(target), int(_pick(o, "status")), int(float(_pick(o, "size") or 0)), str(ref or "-"), str(ua or "-"), str(host or ""), ""
    m = _WEB.match(line) or _WEB2.match(line)
    if not m:
        raise ValueError("format")
    tokens, host = m["prefix"].split(" "), ""
    if len(tokens) < 3:
        raise ValueError("prefix")
    if len(tokens) >= 4 and re.fullmatch(r"\S+:\d{1,5}", tokens[0]) and address(tokens[1]):
        host, tokens = tokens[0].rpartition(":")[0], tokens[1:]
    when, own = _clf(m["ts"], zone)
    method, target = _split(m["req"])
    user = tokens[2] if tokens[2] not in ("-", '""') else ""
    return tokens[0], when, own, method, target, int(m["status"]), 0 if m["size"] == "-" else int(m["size"]), m["ref"] or "-", m["ua"] or "-", host, user


def _web(n: int, lines, s: Source, zone, _year) -> Iterator[Event]:
    for no, line in lines:
        try:
            ip, when, own, method, target, status, size, ref, ua, host, user = _web_line(line, zone)
            ip = address(ip)
            if not ip:
                raise ValueError("address")
        except (ValueError, KeyError, TypeError, OverflowError, AttributeError, RecursionError):
            yield _unread(s, no)
            continue
        if not own:
            s.clock = "set"
        yield Event(n, no, when, "web", "request", host, ip, user, {"method": method, "target": target, "status": status, "size": size, "ua": ua, "ref": ref})


def _iis(n: int, lines, s: Source, _zone, _year) -> Iterator[Event]:
    names: list[str] = []
    for no, line in lines:
        if line.startswith("#"):
            if line.lower().startswith("#fields:"):
                names = line.split(":", 1)[1].split()
            s.skipped += 1
            yield None
            continue
        cols = line.split(" ")
        try:
            if len(cols) != len(names):
                raise ValueError("columns")
            c = dict(zip(names, cols))
            when = iso(f"{c['date']} {c['time']}", timezone.utc)[0]          # IIS always writes UTC
            q = c.get("cs-uri-query", "-")
            target = c["cs-uri-stem"] + (f"?{q}" if q != "-" else "")
            ip = address(c.get("c-ip", ""))
            if not ip:
                raise ValueError("address")
            user = c.get("cs-username", "-")
            yield Event(n, no, when, "web", "request", c.get("cs-host", "") if c.get("cs-host", "-") != "-" else "", ip, "" if user == "-" else user,
                        {"took": int(c["time-taken"]) / 1000 if c.get("time-taken", "").isdigit() else 0, "method": c.get("cs-method", "-").upper(), "target": target, "status": int(c["sc-status"]), "size": int(c["sc-bytes"]) if c.get("sc-bytes", "-").isdigit() else -1, "ua": c.get("cs(User-Agent)", "-").replace("+", " "), "ref": c.get("cs(Referer)", "-")})
        except (ValueError, KeyError):
            yield _unread(s, no)


# ---------------------------------------------------------------- Linux logins
_SYSLOG = re.compile(r"(?:<\d+>)?(?:(?P<mon>[A-Z][a-z]{2})\s+(?P<day>\d{1,2}) (?P<hms>\d{2}:\d{2}:\d{2})(?:\.\d+)?|(?P<iso>\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\S*))\s+(?P<host>\S+)\s+(?P<proc>[\w./()@-]+?)(?:\[(?P<pid>\d+)\])?:\s*(?P<msg>.*)$")
_FROM = r"from (?P<ip>\S+)(?: port \d+)?"
_LINUX = [(what, re.compile(p)) for what, p in (
    ("login_ok", rf"Accepted (?P<how>\S+) for (?P<user>.+?) {_FROM}"),
    ("login_fail", rf"Failed (?P<how>password|publickey|keyboard-interactive/pam|none) for (?:invalid user |illegal user )?(?P<user>.*?) {_FROM}"),
    ("login_fail", rf"Invalid user (?P<user>.*?) {_FROM}"),
    ("login_fail", r"(?:pam_unix|pam_sss)\((?:sshd|dovecot|vsftpd|login|remote|proftpd)[:\w-]*\): authentication failure;.*?rhost=(?P<ip>\S+)(?:\s+user=(?P<user>\S+))?"),
    ("login_fail", rf"(?:User|user) (?P<user>\S+) {_FROM.replace('(?P<ip>', '(?P<ip>')} not allowed because"),
    ("too_many", rf"(?:error: )?maximum authentication attempts exceeded for (?:invalid user )?(?P<user>.*?) {_FROM}"),
    ("probe", rf"(?:Did not receive identification string|Bad protocol version identification .*?|Connection closed by|Connection reset by|Received disconnect|Unable to negotiate with|banner exchange: Connection)(?: {_FROM}| (?P<ip2>[\da-fA-F.:]+) port \d+)"),
    ("session_open", r"pam_unix\((?P<svc>[\w-]+):session\): session opened for user (?P<user>[^\s(]+)(?:\(uid=\d+\))?(?: by (?P<by>\S*?)\(uid=(?P<uid>\d+)\))?"),
    ("session_close", r"pam_unix\((?P<svc>[\w-]+):session\): session closed for user (?P<user>\S+)"),
    ("sudo_fail", r"\s*(?P<user>\S+) : (?:(?P<n>\d+) incorrect password attempts?|user NOT in sudoers|command not allowed)(?: ;.*?COMMAND=(?P<cmd>.*))?"),
    ("sudo", r"\s*(?P<user>\S+) : (?:TTY=(?P<tty>\S+) ; )?PWD=(?P<pwd>.*?) ; USER=(?P<as>\S+) ; (?:TSID=\S+ ; )?COMMAND=(?P<cmd>.*)"),
    ("su", r"(?:Successful su for (?P<as>\S+) by (?P<user>\S+)|\(to (?P<as2>\S+)\) (?P<user2>\S+) on \S+)"),
    ("su_fail", r"FAILED (?:su for (?P<as>\S+) by (?P<user>\S+)|SU \(to (?P<as2>\S+)\) (?P<user2>\S+))|pam_unix\(su(?:-l)?:auth\): authentication failure;.*?ruser=(?P<user3>\S*)"),
    ("user_added", r"new user: name=(?P<name>[^,\s]+)"),
    ("group_added", r"add '(?P<name>[^']+)' to (?:shadow )?group '(?P<group>[^']+)'"),
    ("user_deleted", r"delete user '(?P<name>[^']+)'"),
    ("password_changed", r"(?:pam_unix\((?:passwd|chpasswd):chauthtok\): )?password changed for (?P<name>\S+)"),
    ("user_changed", r"change user '(?P<name>[^']+)' (?P<how>.+)"),
    ("cron", r"\((?P<user>[^)]+)\) CMD \((?P<cmd>.*)\)"),
    ("cron_edit", r"\((?P<user>[^)]+)\) (?:REPLACE|BEGIN EDIT|END EDIT|RELOAD) \((?P<name>[^)]*)\)"),
)]
_SU_SESSION = re.compile(r"session opened for user (\S+?)(?:\(uid=\d+\))? by (\S*?)\(uid=(\d+)\)")


def _linux(n: int, lines, s: Source, zone, year) -> Iterator[Event]:
    last_month, last_text = 0, None
    for no, line in lines:
        m = _SYSLOG.match(line)
        if not m:
            yield _unread(s, no)
            continue
        try:
            if m["iso"]:
                when, own = iso(m["iso"], zone)
            else:
                month = MONTHS[m["mon"].lower()]
                if last_month == 12 and month == 1:
                    year += 1
                elif last_month == 1 and month == 12 and last_text:
                    year -= 1
                last_month, last_text = month, no
                hh, mm, ss = map(int, m["hms"].split(":"))
                when, own = datetime(year, month, int(m["day"]), hh, mm, min(ss, 59), tzinfo=zone), False
                s.year = "set"
        except (ValueError, KeyError):
            yield _unread(s, no)
            continue
        if not own:
            s.clock = "set"
        msg, proc, times = m["msg"], m["proc"].split("/")[-1], 1
        r = re.match(r"message repeated (\d+) times: \[\s*(.*)\]$", msg)
        if r:
            times, msg = min(int(r[1]), 1000), r[2]
        ev = None
        for what, p in _LINUX:
            g = p.search(msg) if what in ("login_fail", "user_added", "group_added", "password_changed", "su") else p.match(msg)
            if not g or what == "su" and "FAILED" in msg:
                continue
            d = {k: v for k, v in g.groupdict().items() if v}
            ip, user = address(d.pop("ip", "") or d.pop("ip2", "")), d.pop("user", "") or d.pop("user2", "") or d.pop("user3", "")
            if "as2" in d:
                d["as"] = d.pop("as2")
            if what in ("sudo", "sudo_fail") and proc != "sudo" or what == "su" and proc not in ("su", "su-l") or what in ("cron", "cron_edit") and "cron" not in proc.lower():
                continue
            if what == "session_open" and d.get("svc") in ("su", "su-l"):
                what, d["as"], user = "su", user, d.get("by") or f"uid{d.get('uid', '')}"
            elif what in ("session_open", "session_close") and d.get("svc") in ("cron", "sudo", "systemd-user", "crond", "polkit-1", "sudo-i"):
                break
            ev = Event(n, no, when, "login", what, m["host"], ip, user.strip()[:80], d | {"proc": proc, "pid": m["pid"] or "", "times": times})
            break
        if ev is None:
            s.skipped += 1
        yield ev if ev is not None else when


# ---------------------------------------------------------------- Windows events
WINDOWS = {4624: "login_ok", 4625: "login_fail", 4634: "logout", 4647: "logout", 4648: "login_as", 4672: "admin_rights", 4688: "process", 4697: "service_installed", 7045: "service_installed", 4698: "task_created", 4702: "task_created", 4720: "user_added", 4722: "user_enabled",
           4723: "password_changed", 4724: "password_reset", 4725: "user_disabled", 4726: "user_deleted", 4728: "group_added", 4732: "group_added", 4756: "group_added", 4738: "user_changed", 4740: "lockout", 4767: "unlock", 4771: "login_fail", 4776: "check", 4768: "ticket",
           1102: "log_cleared", 104: "log_cleared", 5140: "share", 5145: "share", 4104: "script", 4103: "script", 1149: "login_ok_rdp", 21: "session_open", 24: "session_close", 25: "session_open", 5001: "defender_off", 1116: "malware", 1117: "malware", 1006: "malware", 1007: "malware", 4719: "audit_changed"}
_SYS_USERS = re.compile(r"(?i)^(?:system|local service|network service|anonymous logon|dwm-\d+|umfd-\d+|-|)$|\$$")


def _windows_event(n, no, when, eid, host, d, s) -> Event | datetime:
    """d: the fields with their official English names."""
    what = WINDOWS.get(eid)
    if what is None:
        s.skipped += 1
        return when
    g = lambda *names: next((str(d[k]).strip() for k in names if str(d.get(k) or "").strip() not in ("", "-")), "")          # noqa: E731
    ip = address(g("IpAddress", "ClientAddress", "Address", "Param3", "SourceAddress").replace("::ffff:", ""))
    actor, target = g("SubjectUserName"), g("TargetUserName", "TargetSid", "Param1", "User")
    data = {"id": eid}
    if what in ("login_ok", "login_fail", "logout", "admin_rights", "lockout", "check", "ticket", "login_ok_rdp", "unlock"):
        user = target or actor
        if what in ("check", "ticket"):
            code = g("Status").lower()
            if not code or int(code, 16) == 0:
                s.skipped += 1
                return when
            what = "login_fail"
        if what == "login_ok_rdp":
            what, data["type"] = "login_ok", "10"
        data |= {"type": g("LogonType") or data.get("type", ""), "session": g("TargetLogonId", "SubjectLogonId"), "from": g("WorkstationName", "CallerComputerName", "Workstation"), "why": g("SubStatus", "Status", "FailureReason")}
        if what == "login_fail":
            data["why"] = g("SubStatus") if g("SubStatus").lower() not in ("", "0x0") else g("Status", "FailureReason")
        if eid in (4771, 4768, 4776) or what == "lockout":
            data["type"] = ""
    elif what in ("session_open", "session_close"):
        user = target
        data["type"] = "10"
    else:
        user = actor
        data |= {"session": g("SubjectLogonId"), "name": g("TargetUserName", "MemberName", "ServiceName", "TaskName", "ShareName", "Threat Name", "param1") if what != "group_added" else (g("MemberName") or g("MemberSid"))}
        if what == "user_added":
            data["sid"] = g("TargetSid")
        if what == "group_added":
            data["group"] = g("TargetUserName")
            m = re.match(r"(?i)CN=([^,]+)", data["name"])
            data["name"] = m[1] if m else data["name"].split("\\")[-1]
        for key, names in {"cmd": ("CommandLine", "ScriptBlockText", "ImagePath", "ServiceFileName", "TaskContent"), "file": ("RelativeTargetName", "NewProcessName"), "parent": ("ParentProcessName",), "as": ("TargetUserName",), "share": ("ShareName",)}.items():
            v = g(*names)
            if v:
                data[key] = v[:2000]
        if what == "process" and "cmd" not in data:
            data["cmd"] = data.get("file", "")
        if what == "task_created":
            m = re.search(r"<Command>(.*?)</Command>(?:\s*<Arguments>(.*?)</Arguments>)?", data.get("cmd", ""), re.S)
            if m:
                data["cmd"] = f"{m[1]} {m[2] or ''}".strip()
    user = user.split("\\")[-1]
    if what in ("login_ok", "logout", "admin_rights") and (_SYS_USERS.search(user) or data.get("type") in ("0", "4", "5")):
        s.skipped += 1
        return when
    return Event(n, no, when, "windows", what, host.split(".")[0], ip, user, {k: v for k, v in data.items() if v not in ("", None)})


_NS = re.compile(r'\sxmlns(?::\w+)?=(?:"[^"]*"|\'[^\']*\')')


def _windows_xml(n: int, text: str, s: Source, zone) -> Iterator[Event]:
    """Record by record, so that one damaged record does not cost the others."""
    pos, line = 0, 1
    for m in re.finditer(r"<Event[ >].*?</Event>", text, re.S):
        line += text.count("\n", pos, m.start())
        pos = m.start()
        s.lines = max(s.lines, line)
        chunk = m[0]
        if len(chunk) > MAX_LINE * 4 or "<!" in chunk and "<![CDATA[" not in chunk:
            yield _unread(s, line)
            continue
        try:
            e = ET.fromstring(_NS.sub("", chunk))
            sy = e.find("System")
            eid = int(sy.findtext("EventID"))
            when, own = iso(sy.find("TimeCreated").get("SystemTime"), zone)
            d = {}
            for part in (e.find("EventData"), e.find("UserData")):
                if part is None:
                    continue
                for i, x in enumerate(part.iter()):
                    if x is part or len(x):
                        continue
                    d[x.get("Name") or (x.tag if x.tag != "Data" else f"param{i}")] = x.text or ""
            yield _windows_event(n, line, when, eid, sy.findtext("Computer") or "", d, s)
        except (ET.ParseError, ValueError, AttributeError, TypeError):
            yield _unread(s, line)
    s.lines = text.count("\n") + 1


# the Japanese and English words of the event viewer -> official names, per section of the message
_SECTION = {"サブジェクト": "Subject", "件名": "Subject", "Subject": "Subject", "新しいログオン": "Target", "New Logon": "Target", "ログオンを失敗したアカウント": "Target", "Account For Which Logon Failed": "Target", "新しいアカウント": "Target", "New Account": "Target",
            "ターゲット アカウント": "Target", "対象アカウント": "Target", "Target Account": "Target", "ロックアウトされたアカウント": "Target", "Account That Was Locked Out": "Target", "メンバー": "Member", "Member": "Member", "グループ": "Group", "Group": "Group", "アカウント情報": "Target", "Account Information": "Target",
            "資格情報が使用されたアカウント": "Target", "Account Whose Credentials Were Used": "Target", "ユーザー": "Target", "User": "Target", "削除されたアカウント": "Target", "Deleted Account": "Target", "作成者サブジェクト": "Subject", "Creator Subject": "Subject", "ターゲット サブジェクト": "TargetSub", "Target Subject": "TargetSub",
            "ネットワーク情報": "", "Network Information": "", "プロセス情報": "", "Process Information": "", "ログオン情報": "", "Logon Information": "", "エラー情報": "", "Failure Information": "", "詳細な認証情報": "", "Detailed Authentication Information": "", "タスク情報": "", "Task Information": "", "サービス情報": "", "Service Information": "",
            "共有情報": "", "Share Information": "", "追加情報": "", "Additional Information": "", "アクセス要求情報": "", "Access Request Information": "", "属性": "", "Attributes": ""}
_FIELD = {"アカウント名": "UserName", "Account Name": "UserName", "ログオン ID": "LogonId", "Logon ID": "LogonId", "ログオン タイプ": "LogonType", "Logon Type": "LogonType", "ソース ネットワーク アドレス": "IpAddress", "Source Network Address": "IpAddress", "ネットワーク アドレス": "IpAddress", "Network Address": "IpAddress",
          "クライアント アドレス": "IpAddress", "Client Address": "IpAddress", "送信元アドレス": "IpAddress", "ソース アドレス": "IpAddress", "Source Address": "IpAddress", "ワークステーション名": "WorkstationName", "Workstation Name": "WorkstationName", "ソース ワークステーション": "WorkstationName", "Source Workstation": "WorkstationName", "呼び出し元コンピューター名": "WorkstationName", "Caller Computer Name": "WorkstationName",
          "失敗の原因": "FailureReason", "失敗の理由": "FailureReason", "Failure Reason": "FailureReason", "状態": "Status", "Status": "Status", "ステータス": "Status", "サブ ステータス": "SubStatus", "サブステータス": "SubStatus", "Sub Status": "SubStatus", "エラー コード": "Status", "Error Code": "Status", "失敗コード": "Status", "Failure Code": "Status", "結果コード": "Status", "Result Code": "Status",
          "新しいプロセス名": "NewProcessName", "クリエーター プロセス名": "ParentProcessName", "作成元プロセス名": "ParentProcessName", "Creator Process Name": "ParentProcessName", "New Process Name": "NewProcessName", "プロセスのコマンド ライン": "CommandLine", "プロセス コマンド ライン": "CommandLine", "コマンド ライン": "CommandLine", "Process Command Line": "CommandLine", "タスク名": "TaskName", "Task Name": "TaskName", "タスク コンテンツ": "TaskContent", "タスクの内容": "TaskContent", "Task Content": "TaskContent",
          "サービス名": "ServiceName", "Service Name": "ServiceName", "サービス ファイル名": "ServiceFileName", "サービスのファイル名": "ServiceFileName", "Service File Name": "ServiceFileName", "共有名": "ShareName", "Share Name": "ShareName", "相対ターゲット名": "RelativeTargetName", "相対対象名": "RelativeTargetName", "Relative Target Name": "RelativeTargetName", "グループ名": "GroupName", "Group Name": "GroupName", "ログオン アカウント": "UserName", "Logon Account": "UserName"}


_FIELD |= {"セキュリティ ID": "Sid", "Security ID": "Sid"}
_FIELD |= {k.replace(" ", ""): v for k, v in _FIELD.items()}          # the wording of the Japanese texts differs in blanks between versions of Windows
_SECTION |= {k.replace(" ", ""): v for k, v in _SECTION.items()}


def _part(name: str) -> str | None:
    known = _SECTION.get(name, _SECTION.get(name.replace(" ", "")))
    if known is None and re.search(r"サブジェクト$|(?<!Target )Subject$", name):
        return "TargetSub" if "ターゲット" in name else "Subject"
    return known


def _message(text: str) -> dict:
    """「サブジェクト:」 … 「アカウント名:  tanaka」 -> SubjectUserName."""
    d, section = {}, ""
    for line in text.replace("\r", "").split("\n"):
        m = re.match(r"^(\s*)([^:：\t]{1,40})[:：]\s*(.*)$", line)
        if not m:
            continue
        name, value = m[2].strip(), m[3].strip()
        if not value and (part := _part(name)) is not None:
            section = part
            continue
        f = _FIELD.get(name, _FIELD.get(name.replace(" ", "")))
        if f is None:
            continue
        if f == "UserName":
            f = {"Subject": "SubjectUserName", "Member": "MemberName", "Group": "TargetUserName"}.get(section, "TargetUserName")
        elif f == "Sid":
            if section != "Member" or "\\" not in value:
                continue
            f = "MemberSid"
        elif f == "LogonId":
            f = "SubjectLogonId" if section == "Subject" else "TargetLogonId"
        elif f == "GroupName":
            f = "TargetUserName"
        if f not in d or value not in ("", "-"):
            d[f] = value
    return d


def _windows_csv(n: int, text: str, s: Source, zone) -> Iterator[Event]:
    rows = csv.reader(io.StringIO(text), strict=False)
    line, head = 1, None
    csv.field_size_limit(MAX_LINE * 8)
    while True:
        start = line
        try:
            row = next(rows)
        except StopIteration:
            break
        except csv.Error:
            line = rows.line_num + 1
            yield _unread(s, start)
            continue
        line = rows.line_num + 1
        if head is None:
            head = {k: i for i, x in enumerate(row) for k, names in {"time": ("日付と時刻", "Date and Time", "TimeCreated", "日時"), "id": ("イベント ID", "イベントID", "Event ID", "EventID", "Id"), "host": ("コンピューター", "Computer", "MachineName")}.items() if x.strip("\ufeff ") in names}
            continue
        if not row:
            continue
        try:
            t = re.sub(r"\s*(午前|午後|AM|PM)\s*", "", row[head["time"]])
            when, own = iso(t, zone)
            if re.search(r"午後|PM", row[head["time"]]) and when.hour < 12:
                when += timedelta(hours=12)
            eid = int(row[head["id"]])
            msg = max((x for i, x in enumerate(row) if i not in head.values()), key=len, default="")
            d = _message(msg)
            if eid == 4698 and "<Command>" in msg:
                d["TaskContent"] = msg[msg.index("<Command>"):][:2000]
            if eid in (7045, 104, 1102) and not d.get("ServiceName"):
                m = re.search(r"(?:サービス名|Service Name):\s*(.+)", msg)
                f = re.search(r"(?:サービス ファイル名|Service File Name|ImagePath):\s*(.+)", msg)
                d |= {k: v[1].strip() for k, v in (("ServiceName", m), ("ImagePath", f)) if v}
            s.clock = "own" if own else "set"
            if eid in (4624, 4625, 4720, 4732) and not (d.get("TargetUserName") or d.get("SubjectUserName")):
                yield _unread(s, start)          # another wording of Windows: say so instead of staying silent
                continue
            yield _windows_event(n, start, when, eid, row[head["host"]] if "host" in head else "", d, s)
        except (ValueError, KeyError, IndexError):
            yield _unread(s, start)
    s.lines = line - 1


# ---------------------------------------------------------------- firewalls and VPN
_KV = re.compile(r'(\w+)=(?:"((?:[^"\\]|\\.)*)"|(\S*))')


def _fortigate(n: int, lines, s: Source, zone, _year) -> Iterator[Event]:
    for no, line in lines:
        d = {m[1].lower(): m[2] if m[2] is not None else m[3] for m in _KV.finditer(line)}
        try:
            z = d.get("tz", "")
            when, own = iso(f"{d['date']} {d['time']}{z if re.fullmatch(r'[+-][0-9]{4}', z) else ''}", zone)
        except (KeyError, ValueError):
            yield _unread(s, no)
            continue
        if not own:
            s.clock = "set"
        act, sub, kind, msg = d.get("action", "").lower(), d.get("subtype", "").lower(), d.get("type", "").lower(), (d.get("msg", "") + " " + d.get("logdesc", "")).lower()
        ip, user = address(d.get("remip") or d.get("srcip") or d.get("ui", "").partition("(")[2].rstrip(")") or ""), d.get("user", "").strip('"')
        user = "" if user.upper() == "N/A" else user
        what, data = None, {k: d[k] for k in ("tunnelip", "tunnelid", "reason", "srcname", "srcip", "dstip", "dstport", "service", "action", "policyid", "group", "sentbyte", "rcvdbyte", "attack", "cfgpath", "cfgattr", "msg") if d.get(k)}
        if data.get("tunnelip") in ("N/A", "(null)", "0.0.0.0"):
            data.pop("tunnelip")
        if kind == "event" and sub == "vpn":
            if act in ("ssl-login-fail", "ipsec-login-fail") or "login fail" in msg or "phase 1 error" in msg or act == "negotiate" and d.get("status") == "failure":
                what = "login_fail"
            elif act in ("tunnel-up", "ssl-new-con", "ssl-web-pass", "ssl-login-pass") or "tunnel up" in msg:
                what = "login_ok" if act in ("tunnel-up", "ssl-login-pass", "ssl-web-pass") or "tunnel up" in msg else None
            elif act in ("tunnel-down", "ssl-exit-error", "ssl-web-close") or "tunnel down" in msg:
                what = "logout"
        elif kind == "event" and sub in ("system", "user"):
            if act == "login" or "admin login" in msg:
                what = "login_fail" if d.get("status") in ("failed", "failure") or "fail" in msg else "login_ok"
                data["admin"] = "1"
            elif act in ("edit", "add", "delete", "del") and d.get("cfgpath"):
                what, data["name"] = "config_changed", f"{d['cfgpath']} {d.get('cfgobj', '')}".strip()
            elif sub == "user" and ("authentication" in msg or act == "authentication"):
                what = "login_fail" if d.get("status") in ("failure", "failed", "timed_out") else "login_ok" if d.get("status") == "success" else None
        elif kind == "utm" or d.get("attack"):
            what = "utm"
            data["denied"] = "1" if act in ("dropped", "blocked", "deny", "reset", "clear_session") else ""
        elif kind == "traffic":
            what = "traffic"
            data["denied"] = "1" if act in ("deny", "blocked", "drop") else ""
        if what is None:
            s.skipped += 1
            yield when
            continue
        yield Event(n, no, when, "vpn", what, d.get("devname", ""), ip, user, {k: v for k, v in data.items() if v})


_OVPN = re.compile(r"(?P<t>\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}|[A-Z][a-z]{2} [A-Z][a-z]{2}\s+\d{1,2} \d{2}:\d{2}:\d{2} \d{4})\s+(?:us=\d+ )?(?:(?P<who>\S+?/)?(?P<ip>\d{1,3}(?:\.\d{1,3}){3}|[0-9a-fA-F:]{3,}):(?P<port>\d+)\s+)?(?P<msg>.*)$")


def _openvpn(n: int, lines, s: Source, zone, _year) -> Iterator[Event]:
    for no, line in lines:
        m = _OVPN.match(line)
        try:
            if not m:
                raise ValueError("format")
            t = m["t"]
            when = iso(t, zone)[0] if t[0].isdigit() else datetime.strptime(re.sub(r"\s+", " ", t[4:]), "%b %d %H:%M:%S %Y").replace(tzinfo=zone)
        except ValueError:
            yield _unread(s, no)
            continue
        s.clock = "set"
        msg, user, ip, what, data = m["msg"], (m["who"] or "").rstrip("/"), address(m["ip"] or ""), None, {}
        g = re.match(r"\[(\S*)\] Peer Connection Initiated with \[AF_INET6?\]([\d.a-fA-F:]+):\d+", msg)
        if g:
            what, user, ip = "login_ok", g[1] or user, address(g[2])
        elif "MULTI: Learn:" in msg or "MULTI_sva: pool returned IPv4=" in msg:
            g = re.search(r"Learn: (\d+\.\d+\.\d+\.\d+) ->|IPv4=(\d+\.\d+\.\d+\.\d+)", msg)
            if g:
                what, data["tunnelip"] = "tunnel", g[1] or g[2]
        elif "AUTH_FAILED" in msg or "Auth Username/Password verification failed" in msg or "TLS Auth Error" in msg:
            what = "login_fail"
        elif "TLS Error: TLS key negotiation failed" in msg or "TLS handshake failed" in msg:
            what = "probe"
        elif "client-instance exiting" in msg or "Inactivity timeout" in msg:
            what = "logout"
        if what is None or not ip:
            s.skipped += 1
            yield when
            continue
        yield Event(n, no, when, "vpn", what, "", ip, user, data)


# ---------------------------------------------------------------- which format is it?
def _unread(s: Source, no: int):
    s.unread += 1
    if len(s.samples) < 20:
        s.samples.append(no)
    return None


def _numbered(text: str, s: Source) -> Iterator[tuple[int, str]]:
    no = 0
    for no, line in enumerate(text.split("\n"), 1):
        if no > MAX_LINES:
            raise AIError("log_too_long", n=MAX_LINES)
        line = line.rstrip("\r").strip("\x00")
        if not line.strip():
            continue
        if len(line) > MAX_LINE:
            s.long += 1
            continue
        yield no, line
    s.lines = no if text.endswith("\n") is False else no - 1


_LINEWISE = {"web": _web, "iis": _iis, "linux": _linux, "fortigate": _fortigate, "openvpn": _openvpn}


def recognise(text: str) -> str:
    head = text[:200_000]
    if re.search(r"<Event[ >]", head) and "<System>" in head:
        return "windows-xml"
    first = head.lstrip("\ufeff \r\n").split("\n", 1)[0]
    if ("イベント ID" in first or "Event ID" in first or "イベントID" in first) and "," in first:
        return "windows-csv"
    if re.search(r"(?mi)^#Fields:.*\bc-ip\b", head):
        return "iis"
    lines = [x for x in head.split("\n")[:400] if x.strip()][:120]
    score = Counter()
    for x in lines:
        x = x.rstrip("\r")
        if "devname=" in x or "logid=" in x or re.search(r"\bdate=\d{4}-\d\d-\d\d\b.*\btime=", x):
            score["fortigate"] += 1
        elif _SYSLOG.match(x):
            score["linux"] += 1
        elif x.lstrip()[:1] == "{" or _WEB2.match(x):
            score["web"] += 1
        elif _OVPN.match(x):
            score["openvpn"] += 1
    if not score or score.most_common(1)[0][1] < .4 * len(lines):
        raise AIError("log_unknown")
    return score.most_common(1)[0][0]


def whole(raw: bytes) -> str:
    """The text of a file. The event viewer writes all records into one single line; here each gets its own, so that a line number says something."""
    raw = unpack(raw)
    text = evtx_to_xml(raw) if raw[:7] == b"ElfFile" else text_of(raw)
    return re.sub(r"</Event>[ \t]*(?=<Event[ >])", "</Event>\n", text) if "<Event" in text[:4000] else text


def read(n: int, name: str, raw: bytes, zone: timezone = JST, year: int | None = None) -> tuple[Source, list[Event]]:
    """All events of one file. zone: for lines without a time zone. year: for lines without a year."""
    text = whole(raw)
    if not text.strip():
        raise AIError("log_empty")
    s = Source(name)
    s.format = recognise(text)
    now = datetime.now(zone)
    year = year or now.year
    if s.format == "windows-xml":
        found = _windows_xml(n, text, s, zone)
    elif s.format == "windows-csv":
        found = _windows_csv(n, text, s, zone)
    else:
        found = _LINEWISE[s.format](n, _numbered(text, s), s, zone, year)
    events, times = [], []
    for e in found:
        if e is None:
            continue
        t = e if isinstance(e, datetime) else e.time
        times.append(t)
        if t is not e:
            events.append(e)
    if not times:
        raise AIError("log_unknown")
    s.events = len(events)
    s.first, s.last, s.gaps = min(times), max(times), _gaps(times)
    s.format = s.format.split("-")[0]
    return s, events


def _gaps(times: list[datetime]) -> list[tuple[datetime, datetime]]:
    """Long silences in a log that is otherwise never silent for long: the log is missing there, or somebody removed it."""
    t = sorted(times)
    if len(t) < 200:
        return []
    steps = sorted((b - a).total_seconds() for a, b in zip(t, t[1:]))
    usual = steps[int(len(steps) * .998)]          # night breaks of an office log count as usual
    limit = max(1800., 6 * usual)
    big = [(a, b) for a, b in zip(t, t[1:]) if (b - a).total_seconds() > limit]
    return big[:20] if len(big) <= max(3, (t[-1] - t[0]).days // 5) else []
