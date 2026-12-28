"""What does a command do? Turns the commands that an intruder typed into a code that every language of the program has words for.

Used for commands inside web requests (also when they are packed in base64), for sudo and cron, and for the processes, services
and tasks of Windows. It only names what stands in the log. Nothing is ever run.
"""
from __future__ import annotations

import base64
import binascii
import json
import re
from functools import lru_cache
from urllib.parse import unquote_plus

_D = [(code, re.compile(p, re.I)) for code, p in (
    # covering the traces
    ("erase_logs", r"wevtutil(?:\.exe)?\s+(?:cl|clear-log)|clear-eventlog|remove-eventlog|history\s+-c|unset\s+histfile|(?:rm|shred|truncate)\b.{0,60}(?:/var/log|\.bash_history|\\winevt\\)|(?:>|cat\s+/dev/null\s*>)\s*/var/log/|journalctl\s+--(?:rotate|vacuum)"),
    ("erase_backups", r"vssadmin(?:\.exe)?\s+delete\s+shadows|wmic(?:\.exe)?\s+shadowcopy\s+delete|bcdedit(?:\.exe)?.{0,60}(?:recoveryenabled\s+no|ignoreallfailures)|wbadmin(?:\.exe)?\s+delete"),
    ("stop_guard", r"set-mppreference.{0,80}-disable|disablerealtimemonitoring|(?:sc|net)(?:\.exe)?\s+stop\s+\"?(?:windefend|sense|mssec|wdnissvc|eventlog)|setenforce\s+0|(?:systemctl|service)\s+(?:stop|disable)\s+(?:auditd|rsyslog|fail2ban|ufw|firewalld|clamav)|(?:stop|disable)\s+(?:auditd|rsyslog|fail2ban|ufw|firewalld)|netsh.{0,40}(?:firewall|advfirewall).{0,40}\boff\b|iptables\s+-F"),
    # staying
    ("new_user", r"\bnet1?(?:\.exe)?\s+user\s+\S+\s+.{0,60}/add|new-localuser|\b(?:useradd|adduser)\b(?!.*(?:sudo|wheel)\s*$)"),
    ("new_admin", r"\bnet1?(?:\.exe)?\s+(?:local)?group\s+.{0,60}/add|add-localgroupmember|usermod\s+.{0,40}(?:sudo|wheel|admin)|adduser\s+\S+\s+(?:sudo|wheel)|gpasswd\s+-a|/etc/sudoers|visudo"),
    ("password_set", r"\bnet1?(?:\.exe)?\s+user\s+\S+\s+(?!/)\S+|(?<!/etc/)(?<![\w-])(?:passwd|chpasswd)\b(?!\S)"),
    ("stay", r"schtasks(?:\.exe)?.{0,20}/create|new-scheduledtask|\bcrontab\b\s+(?!-l)|/etc/cron|authorized_keys|\bsc(?:\.exe)?\s+(?:\\\\\S+\s+)?create|new-service|currentversion\\run|systemctl\s+enable|/etc/rc\.local|/etc/systemd/system"),
    # taking
    ("dump_passwords", r"lsass|sekurlsa|mimi" r"katz|ntds\.dit|ntdsutil|reg(?:\.exe)?\s+save\s+.{0,20}(?:sam|system|security)|/etc/shadow|secretsdump|hashdump|vaultcmd|cmdkey\s+/list"),
    ("read_db", r"\bmysqldump\b|\bpg_dump\b|\bsqlcmd\b|\bmysql\b.{0,80}\s-e|\bselect\b.{1,80}\bfrom\b|wp\s+(?:user|db)\s"),
    ("send_out", r"\b(?:scp|sftp|rsync)\b.{0,120}\S+@\S+:|\bcurl\b.{0,120}(?:\s-T\b|--upload-file|\s-F\b|--data-binary\s+@)|\brclone\b.{0,40}(?:copy|sync|move)|\bftp\b.{0,40}\bput\b|\bnc\b.{0,60}<|invoke-(?:restmethod|webrequest).{0,80}-infile|megacmd|mega-put|dnsteal|exfil"),
    ("pack", r"\b(?:tar)\s+(?:-?\w*c\w*)\b|\bzip\b\s+-?\w|\b7z(?:a|\.exe)?\s+a\b|\brar(?:\.exe)?\s+a\b|compress-archive|\bgzip\b|makecab"),
    # bringing tools, opening a way
    ("reverse_shell", r"/dev/tcp/|\bnc(?:at)?\b.{0,60}\s-(?:e|c)\b|\bmkfifo\b|\bsocat\b.{0,60}exec|bash\s+-i|-e\s+/bin/(?:ba)?sh|pty\.spawn|fsockopen|new-object\s+(?:system\.)?net\.sockets"),
    ("fetch_tool", r"\b(?:wget|curl)\b(?:\.exe)?\s+.{0,200}(?:https?|ftp)://|\b(?:wget|curl)\b\s+\S*\.\S+/|certutil(?:\.exe)?.{0,40}-urlcache|bitsadmin(?:\.exe)?.{0,20}/transfer|invoke-webrequest|\biwr\b|downloadstring|downloadfile|start-bitstransfer|\btftp\b"),
    ("crack", r"\b(?:john|hashcat|hydra|medusa)\b|hashcrack|rockyou|wordlist"),
    ("hidden_command", r"powershell(?:\.exe)?.{0,120}\s-e(?:nc|ncodedcommand|c)?\s+[A-Za-z0-9+/=]{16,}|frombase64string|\bbase64\s+(?:-d|--decode)|\biex\b|invoke-expression|\bmshta(?:\.exe)?\b|\bregsvr32(?:\.exe)?\b.{0,40}/i:http"),
    ("remote_run", r"psexec|wmic(?:\.exe)?\s+/node|winrs\b|invoke-command|enter-pssession|wmiexec|smbexec"),
    ("unpack", r"\btar\s+-?\w*x|\bunzip\b|expand-archive|\bgunzip\b"),
    ("make_runnable", r"\bchmod\b\s+(?:\+x|[0-7]*[1357]\b|[0-7]{3,4})"),
    # looking around
    ("read_settings", r"wp-config|\.env\b|web\.config|config(?:uration)?\.(?:php|inc|ya?ml|json|ini)|settings\.py|database\.yml|my\.cnf|\.pgpass"),
    ("list_users", r"/etc/passwd|/etc/group|\bgetent\s+passwd|\bnet1?(?:\.exe)?\s+(?:user|localgroup|group|accounts)\b(?!.*?/(?:add|del))|get-(?:local|ad)user|\blast(?:log)?\b(?!\S)|\bwho\b(?!\S)|\bw\b$|quser|query\s+user"),
    ("who_am_i", r"\bwhoami\b|^id(?:\s|$)|\bid\s+-\w|\bgroups\b(?!\S)"),
    ("network", r"\b(?:ifconfig|ipconfig|netstat|ss|arp|route|ip\s+(?:a|addr|route|r|n|neigh))\b|/etc/(?:resolv\.conf|hosts|network)|\bnltest\b|\bnslookup\b|\btracert?(?:oute)?\b|\bdig\b|\bget-net\w+"),
    ("scan_inside", r"\bn" r"map\b|\bmasscan\b|net1?(?:\.exe)?\s+view|\bping\b\s|test-netconnection|\bfping\b|\bnbtscan\b|advanced[_ ]?ip[_ ]?scanner|\bdsquery\b|\badfind\b|bloodhound|sharphound"),
    ("processes", r"\bps\b(?:\s|$)|\btasklist\b|\btop\b|get-process|get-service|\bsystemctl\s+(?:list|status)|\bsc(?:\.exe)?\s+query"),
    ("system", r"\buname\b|systeminfo|/etc/(?:os-release|issue|profile|\w*release)|/proc/(?:cpuinfo|meminfo|version)|\blsb_release\b|\bhostname\b|\bdf\b|\bfree\b|\buptime\b|\bdate\b|\blscpu\b|\bver\b$|\benv\b$|\bprintenv\b|\bdpkg\s+-l|\brpm\s+-qa"),
    ("list_files", r"^(?:ls|dir|find|tree|du|pwd|locate)\b|\bget-childitem\b|\bfind\s+/"),
    ("read_file", r"^(?:cat|less|more|head|tail|type|get-content|strings|vi|vim|nano)\b"),
    ("remove", r"\b(?:rm|del|rmdir|remove-item|unlink)\b"),
    ("copy", r"\b(?:cp|mv|copy|xcopy|robocopy|move)\b"),
    ("become_root", r"^(?:sudo\s+)?(?:su|bash|sh|zsh)\b|/bin/(?:ba|z|da)?sh\b|/usr/bin/su\b|sudo\s+-[isu]"),
    ("run_script", r"\b(?:python\d?|perl|php|ruby|node|powershell|pwsh|cmd|cscript|wscript|rundll32)(?:\.exe)?\b|^\.{0,2}/\S+"),
)]
# in the order of an attack: used to sum up what happened
WEIGHT = {"erase_logs": 9, "erase_backups": 9, "send_out": 9, "dump_passwords": 9, "read_db": 8, "new_admin": 8, "new_user": 8, "reverse_shell": 8, "stay": 8, "stop_guard": 8, "read_settings": 7, "remote_run": 7, "hidden_command": 7, "pack": 6, "fetch_tool": 6, "crack": 6, "password_set": 6,
          "scan_inside": 5, "run_script": 4, "become_root": 5, "list_users": 4, "copy": 3, "remove": 3, "make_runnable": 3, "unpack": 3, "read_file": 3, "network": 2, "processes": 2, "system": 1, "who_am_i": 1, "list_files": 2}


@lru_cache(maxsize=20000)
def meaning(cmd: str) -> str:
    """The most telling code for a command, or "other"."""
    text = cmd.strip()[:4000]
    for code, p in _D:
        if p.search(text):
            return code
    return "other"


_WORDS = re.compile(r"^(?:sudo\s+)?(?:/(?:usr/)?s?bin/)?(?:whoami|id|uname|ls|cat|pwd|ps|who|last|df|netstat|ss|ifconfig|ip|wget|curl|nc|ncat|bash|sh|python\d?|perl|php|ruby|find|grep|tar|zip|unzip|chmod|chown|rm|cp|mv|echo|mkdir|crontab|hostname|uptime|date|clear|head|tail|w|env|free|dir|type|net1?|ipconfig|systeminfo|tasklist|powershell|cmd|certutil|ping|nslookup|dig|mysql|mysqldump|scp|ssh|useradd|passwd|su|touch|which|history|lsb_release|route|arp|nmap|base64|gzip|sleep|kill|top|dpkg|apt|yum|service|systemctl|ver|reg|sc|schtasks|vssadmin|wevtutil|wmic|whereis)(?:\.exe)?(?:\s|$|;|\|)", re.I)
_PATHLIKE = re.compile(r"^\.{0,2}/[\w./-]+\.(?:sh|py|pl)\b")


def _command(text: str) -> str | None:
    """The text as a command, if it is one."""
    text = text.strip().strip("\x00")
    if text[:1] == "[" and text[-1:] == "]":
        try:
            parts = json.loads(text)
        except ValueError:
            parts = None
        if isinstance(parts, list) and parts and all(isinstance(x, (str, int)) for x in parts):
            text = " ".join(map(str, parts))
    if not 1 < len(text) < 4000 or not all(c.isprintable() or c in "\t\n" for c in text):
        return None
    return " ".join(text.split()) if _WORDS.match(text) or _PATHLIKE.match(text) else None


@lru_cache(maxsize=50000)
def commands(target: str) -> tuple[str, ...]:
    """Commands in the parameters of a request: as they are, or packed in base64 or hex."""
    query = target.partition("?")[2]
    out = []
    for pair in query.split("&")[:50]:
        value = pair.partition("=")[2] if "=" in pair else pair
        if not value or len(value) > 8000:
            continue
        plain = unquote_plus(value)
        found = _command(plain)
        if found is None and len(value) >= 4:
            tight = plain.replace(" ", "+").strip()
            if re.fullmatch(r"[A-Za-z0-9+/_-]{4,}={0,2}", tight):
                try:
                    found = _command(base64.b64decode(tight.replace("-", "+").replace("_", "/") + "=" * (-len(tight) % 4), validate=True).decode("utf-8"))
                except (binascii.Error, ValueError):
                    pass
            if found is None and re.fullmatch(r"(?:[0-9a-fA-F]{2}){3,}", tight):
                try:
                    found = _command(bytes.fromhex(tight).decode("utf-8"))
                except ValueError:
                    pass
        if found:
            out.append(found)
    return tuple(out)


def decode_powershell(cmd: str) -> str:
    """powershell -enc …: the command that is packed inside, for reading only."""
    m = re.search(r"(?i)\s-e(?:nc|ncodedcommand|c)?\s+([A-Za-z0-9+/=]{16,})", cmd)
    if not m:
        return ""
    try:
        text = base64.b64decode(m[1] + "=" * (-len(m[1]) % 4)).decode("utf-16-le")
    except (binascii.Error, ValueError):
        return ""
    return text[:1000] if text and sum(c.isprintable() for c in text) > .9 * len(text) else ""
