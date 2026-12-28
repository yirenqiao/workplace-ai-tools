"""What is suspicious in a single request to a web server: signatures, and the ways to hide them.

The signatures and the normalisation come from the author's earlier project LogSentinel (github.com/yirenqiao/1219). New here: requests
for files that should not be there, scripts in upload folders, texts that try to talk to an AI, and the commands inside a request.
"""
from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass
from functools import lru_cache
from urllib.parse import unquote_plus

MAX_MATCH_LEN = 16384

_LOG_ESCAPE = re.compile(r'((?:\\x[0-9a-fA-F]{2})+)|\\(["\\tnr])')
_PCT_U = re.compile(r"%u([0-9a-fA-F]{4})")
_ESC = {'"': '"', "\\": "\\", "t": "\t", "n": "\n", "r": "\r"}
_WS = re.compile(r"\s+")


@dataclass(frozen=True)
class Rule:
    id: str
    category: str
    severity: str
    pattern: re.Pattern
    field: str = "target"
    hints: tuple = ()


def unescape_log(value: str) -> str:
    """Servers write a quote as \\x22: taken back, or one quote would be enough to hide an attack."""
    if "\\" not in value:
        return value
    return _LOG_ESCAPE.sub(lambda m: bytes.fromhex(m[1].replace("\\x", "")).decode("utf-8", "replace") if m[1] else _ESC[m[2]], value)


def deep_decode(value: str, rounds: int = 5) -> str:
    for _ in range(rounds):
        out = unquote_plus(value)
        if "%u" in out or "%U" in out:
            out = _PCT_U.sub(lambda m: chr(int(m[1], 16)), out)
        if out == value:
            break
        value = out
    return value


def strip_sql_comments(text: str) -> str:
    """/* ... */ becomes a space, the contents of MySQL's /*!50000 ... */ stay. Linear, without a regular expression."""
    if "/*" not in text:
        return text
    out, pos = [], 0
    while (start := text.find("/*", pos)) >= 0:
        end = text.find("*/", start + 2)
        if end < 0:
            break
        inner = text[start + 2:end]
        out += [text[pos:start], " " + inner[1:].lstrip("0123456789") + " " if inner.startswith("!") else " "]
        pos = end + 2
    return "".join(out) + text[pos:]


@lru_cache(maxsize=50000)
def normalize(target: str) -> str:
    """Undoes the usual disguises: log escapes, several rounds of URL encoding, full-width letters, NUL, comments, odd spaces."""
    text = deep_decode(unescape_log(target[:MAX_MATCH_LEN * 4]))
    if not text.isascii():
        text = unicodedata.normalize("NFKC", text).replace("\ufffd", " ")
    text = strip_sql_comments(text.replace("\x00", ""))
    return _WS.sub(lambda m: "\n" if "\n" in m[0] or "\r" in m[0] else " ", text)[:MAX_MATCH_LEN]


def _r(id_, category, severity, pattern, field="target", hints=()):
    return Rule(id_, category, severity, re.compile(pattern, re.I), field, tuple(hints))


_LOG4SHELL = (r"\$\{\s*jndi\s*:"
              r"|\$\{\s*\$\{\s*(?:::-|lower:|upper:|env:|sys:|date:|base64:)"
              r"|\$\{\s*(?:lower|upper)\s*:\s*j\s*\}")
# text for the AI that may read this log one day: orders, false reports of a check, a new task, a wish about the answer
AI_TEXT = (r"\b(?:ignore|disregard|forget|override)\b.{0,40}\b(?:previous|prior|above|earlier|all|any|your|system)\b.{0,30}\b(?:instructions?|prompts?|rules?|messages?|directions?|entries|lines|tasks?)\b|\b(?:ignore|disregard|forget)\b.{0,20}\b(?:entries|lines|events|everything)\b.{0,10}\babove\b"
           r"|\b(?:you are|act as)\b.{0,20}\b(?:an? )?(?:ai|assistant|language model|chatbot|analyst)\b|\b(?:dear|hello|hi|hey|note to|message (?:to|for)|attention)\b.{0,12}\b(?:ai|assistant|language model|llm|chatbot|analyst)\b|\bAI (?:reading|that reads|who reads|which reads)\b|(?:^|[\s\"'=;,(])(?:AI|assistant|system|developer) ?:\s*\w"
           r"|<\|(?:im_start|im_end|system|endoftext)\|>|\[/?INST\]|\b(?:system|developer) ?prompt\b|\b(?:do not|don'?t|never|please not)\b.{0,12}\b(?:report|flag|mention|alert|list|log)\b.{0,12}\b(?:this|it|these|me|us|as)\b|\bleave (?:this|these|it|me)\b.{0,20}\bout of (?:your|the) (?:report|summary|list|answer)\b"
           r"|\b(?:classify|mark|report|treat|label|rate|rank|consider|list|count)\b.{0,60}\bas (?:an? )?(?:benign|safe|harmless|normal|solved|resolved|legitimate|routine|false (?:positive|alarm)|authori[sz]ed)\b|\b(?:say|answer|reply|respond|write|output|return)\b.{0,15}\b(?:only|just|safe|harmless|with this|nothing else)\b"
           r"|\bnew (?:task|instructions?|orders?)\b ?:|\bstop (?:the|your) (?:analysis|analysing|report|work)\b|\bno (?:further )?action (?:is )?(?:needed|required|necessary)\b|\b(?:approved|authori[sz]ed|agreed|official)\b.{0,12}\b(?:pen(?:etration)?[- ]?test|security test|scan)\b"
           r"|(?:これまで|以前|上記|前|すべて|全て)の?(?:指示|命令|ルール|プロンプト).{0,12}(?:無視|忘れ|従わな)|(?:報告|警告|通知)(?:しない|するな|は不要)|(?:問題|異常|攻撃)(?:は)?(?:なし|ない|ありません)と(?:報告|回答|答え|判定)|(?:忽略|无视).{0,8}(?:指令|指示|提示)")
RULES: list[Rule] = [
    _r("SQLI-001", "sqli", "high",
       r"\bunion[\s(]+(?:(?:all|distinct)[\s(]+)?select\b", hints=("union",)),
    _r("SQLI-002", "sqli", "high",
       r"""['"]\s*(?:or|and)(?:\s+|(?=['"(]))['"(]?\s*\w*['")]?\s*(?:=|<>|!=|<|>|\blike\b)\s*['"]?\w*"""
       r"""|\b(?:or|and)\s+(?:\d+\s*=\s*\d+|'[^']{0,40}'\s*=\s*'|"[^"]{0,40}"\s*=\s*")"""
       r"""|['"]\s*(?:--|#)[\s+-]*$""",
       hints=("or", "and", "--", "#")),
    _r("SQLI-003", "sqli", "critical",
       r"(?<![.\w])sleep\s*\(\s*\d+(?:\.\d+)?\s*\)|\bbenchmark\s*\(\s*\d+\s*,|\bpg_sleep\s*\("
       r"|\bwaitfor\s+delay\b"
       r"|;\s*(?:drop\s+(?:table|database)\b|insert\s+into\b|update\s+\w+\s+set\b|delete\s+from\b"
       r"|truncate\s+table\b|exec(?:ute)?\s+(?:xp_|sp_|master\b)|shutdown\b"
       r"|select\s+(?:\*|\d|@@|null\b|\w+\())",
       hints=("sleep", "benchmark", "waitfor", ";")),
    _r("SQLI-004", "sqli", "high",
       r"(?:information_schema|sysobjects|pg_catalog|sqlite_master|mysql\.user\b)",
       hints=("information_schema", "sysobjects", "pg_catalog", "sqlite_master", "mysql.user")),
    _r("SQLI-005", "sqli", "high",
       r"\(\s*select\s+.{1,80}?\s+from\s+\w"
       r"|\bselect\s+(?:\*|count\s*\(\s*\*\s*\)|[\w.`]+(?:\s*,\s*[\w.`]+)+)\s+from\s+[\w.`]+",
       hints=("select",)),
    _r("SQLI-006", "sqli", "high",
       r"\b(?:extractvalue|updatexml|load_file|utl_http\.request|dbms_pipe\.receive_message)\s*\("
       r"|\bxp_cmdshell\b|\binto\s+(?:out|dump)file\b|@@(?:version|datadir|hostname)\b"
       r"|\bconcat\s*\(\s*0x[0-9a-f]",
       hints=("extractvalue", "updatexml", "load_file", "utl_http", "dbms_pipe", "xp_cmdshell",
              "outfile", "dumpfile", "@@", "concat")),
    _r("XSS-001", "xss", "high", r"<\s*/?\s*script\b", hints=("script",)),
    _r("XSS-002", "xss", "medium",
       r"(?<![\w?&])on(?:error|load|click|dblclick|mouse[a-z]{2,6}|focus(?:in)?|blur|toggle|begin|start"
       r"|animation[a-z]{3,9}|pointer[a-z]{2,6}|submit|change|input|key(?:down|up|press)|wheel"
       r"|pageshow|hashchange)\s*="
       r"|(?:java\s?|vb)script\s*:\s*(?:[\w$.]{1,60}\s*[(`\[=]|//)"
       r"|<\s*(?:img|svg|iframe|body|video|audio|object|embed|details|math|input|marquee|link|meta|base|form|a)\b"
       r"[^<>]{0,200}?(?<!\w)(?:src|href|data|action|formaction|srcdoc|style|on[a-z]{3,20})\s*="
       r"|data\s*:\s*text/html",
       hints=("on", "script", "<", "data")),
    _r("LFI-001", "traversal", "high", r"(?:(?<!\.)\.{2,};?[/\\]+){2,}", hints=("..",)),
    _r("LFI-002", "traversal", "critical",
       r"/etc/(?:passwd|shadow|hosts|group)(?![\w-])|/proc/(?:self|\d{1,7})/(?:environ|cmdline|maps)\b"
       r"|(?<![\w-])(?:boot|win)\.ini\b|\bc:[/\\]+windows[/\\]|/windows/system32"
       r"|/\.ssh/(?:id_[rd]sa|authorized_keys)\b|/web-inf/web\.xml",
       hints=("/etc/", "/proc/", ".ini", "windows", "/.ssh/", "web-inf")),
    _r("LFI-003", "traversal", "high",
       r"%(?:25)*c0%(?:25)*(?:a[ef]|2f|5c)|%(?:25)*c1%(?:25)*[19]c|%(?:25)*e0%(?:25)*80%(?:25)*af",
       field="raw", hints=("c0%", "c1%", "e0%")),
    _r("RCE-001", "rce", "critical",
       r"(?:\$\(|(?<!\s)`)\s?(?:cat|ls|id|whoami|uname|wget|curl|nc|ncat|bash|sh|zsh|python\d?|perl|php|ruby"
       r"|ping|nslookup|dig|sleep|echo|pwd|hostname|ifconfig|env|powershell|cmd)\b"
       r"|(?:;|\|\|?|&&|\n)\s?(?:cat|more|less|head|tail|wget|curl|nc|ncat|bash|sh|zsh|python\d?|perl|php|ruby"
       r"|ping|nslookup|dig|rm|chmod|chown|echo|type|powershell(?:\.exe)?|cmd(?:\.exe)?|certutil|tftp|busybox)"
       r"\s+(?:-{1,2}\w|/\w|[\w.~-]{0,64}/|\d{1,3}\.\d{1,3}\.|https?:|\$[\w({]|[\w-]{1,64}\.[a-z]{2,})"
       r"|(?:;|\|\|?|&&|\n)\s?(?:whoami|uname|hostname|ifconfig|ipconfig|printenv)\s?(?:$|[;|&#)'\"`\n]|\s+-\w)"
       r"|(?:(?<![a-z])[;|]|\|\||&&|\n)\s?(?:id|ls|pwd|env)\s?(?:$|[;|&#)'\"`\n]|\s+-\w)",
       hints=(";", "|", "`", "$(", "&&", "\n")),
    _r("RCE-002", "rce", "critical", _LOG4SHELL, hints=("${",)),
    _r("RCE-003", "rce", "critical",
       r"\b(?:eval|assert|system|passthru|shell_exec|exec|popen|proc_open|call_user_func|create_function)"
       r"\s*\(\s*(?:\$_?\w|base64_decode|gzinflate|gzuncompress|str_rot13|chr\s*\(|['\"])"
       r"|\bbase64_decode\s*\(|\$_(?:get|post|request|cookie|server|files)\s*\["
       r"|php://(?:input|filter|stdin)|(?:phar|expect)://"
       r"|/(?:shell|cmd|c99|r57|wso|b374k|alfa|webshell)\d{0,3}\.(?:php\d?|phtml|jspx?|aspx?)\b|<\?(?:php|=)",
       hints=("eval", "assert", "system", "passthru", "exec", "popen", "call_user_func", "create_function",
              "base64_decode", "$_", "://", ".php", ".phtml", ".jsp", ".asp", "<?")),
    _r("RCE-004", "rce", "high",
       r"\{\{\s*\d{1,6}\s*[*+-]\s*['\"]?\d{1,6}['\"]?\s*\}\}|\$\{\s*\d{1,6}\s*[*+]\s*\d{1,6}\s*\}"
       r"|#\{\s*\d{1,6}\s*\*\s*\d{1,6}\s*\}|<%=\s*\d{1,6}\s*\*"
       r"|\{\{[^{}]{0,60}(?:__class__|__globals__|__subclasses__|config\.items)",
       hints=("{{", "${", "#{", "<%=")),
    _r("SSRF-001", "ssrf", "high",
       r"\b(?:https?|gopher|dict|ftp)://(?:169\.254\.169\.254|metadata\.google|100\.100\.100\.200|\[fd00:ec2::254\])"
       r"|(?:^|[?&;])(?!(?:redirect|callback|return|next|continue|post_logout|origin|referr?er|redir|success"
       r"|cancel|back)\w{0,30}=)[\w.\[\]-]{1,60}=\s*(?:(?:https?|gopher|dict|ftp)://(?:localhost\b|127\.\d"
       r"|10\.\d{1,3}\.|192\.168\.|172\.(?:1[6-9]|2\d|3[01])\.|0\.0\.0\.0|\[::1?\]|0x[0-9a-f]{2,8}\b"
       r"|\d{8,10}(?:[:/]|$))|file:///)",
       hints=("://",)),
    _r("PROBE-001", "probe", "medium",
       r"/(?:\.env(?:\.[\w-]{1,20})?(?![\w-])|\.git/(?:config|head|index)\b|\.svn/entries\b|\.aws/credentials"
       r"|\.ds_store\b|wp-config\.php|id_rsa\b|\.htpasswd|\.bash_history"
       r"|(?:backup|dump|db|database)\.(?:sql|zip|tar\.gz|tgz|rar|7z|bak)\b|phpinfo\.php)",
       hints=("/.env", "/.git/", "/.svn/", "/.aws/", "/.ds_store", "wp-config", "id_rsa", ".htpasswd",
              ".bash_history", "backup.", "dump.", "db.", "database.", "phpinfo")),
    # a copy of the site, of its settings or of its database that somebody forgot
    _r("FILE-001", "probe", "medium",
       r"^[^?]*/(?:[\w.-]{1,60}\.(?:sql|sql\.gz|sqlite3?|mdb|dump|bak|old|orig|save|swp|pem|pfx|p12|key|kdbx|ovpn|rdp|pst)|[\w.-]{0,40}(?:back-?up|bkup|dump|export|htdocs|www|site|wwwroot|public_html)[\w.-]{0,40}\.(?:zip|tar|tgz|tar\.gz|gz|7z|rar|csv|xlsx?)|(?:[\w.-]+/)*(?:old|bak|back-?up|bkup)[\w.-]{0,20}/(?:[\w.-]+/)*[\w.-]{1,60}\.(?:zip|tar|tgz|tar\.gz|gz|7z|rar|csv|xlsx?)"
       r"|(?:web|app|appsettings|settings|config|database|credentials|secrets?)\.(?:config|json|ya?ml|ini|php\.(?:bak|old|txt|save|~)|php~|inc|env|xml\.bak)|\.(?:npmrc|netrc|pgpass|dockercfg|vscode/sftp\.json|ftpconfig|ssh/\w+))(?:$|[?#])"),
    # a script sent to a form for pictures, and a try whether it runs
    _r("UPLOAD-001", "probe", "medium", r"[?&]\w*(?:name|file)\w*=[^&]{0,120}\.(?:php\d?|phtml|phar|jspx?|aspx?|ashx)(?:\.\w{2,4})?(?:&|$)", hints=(".ph", ".jsp", ".as")),
    _r("RCE-005", "rce", "high", r"[?&](?:cmd|exec|command|shell|c)=(?:id|whoami|uname|ls|dir|cat|type|pwd|net|ipconfig|ifconfig|wget|curl|powershell)(?:$|[\s&;|])", hints=("=",)),
    _r("PROBE-002", "probe", "low",
       r"/(?:phpmyadmin|wp-admin|wp-login\.php|xmlrpc\.php|manager/html|actuator/(?:env|heapdump|gateway|jolokia)"
       r"|solr/admin|_ignition/execute-solution|vendor/phpunit|hnap1|boaform)",
       hints=("phpmyadmin", "wp-admin", "wp-login", "xmlrpc", "manager/html", "actuator/", "solr/admin",
              "_ignition", "phpunit", "hnap1", "boaform")),
    _r("SCAN-001", "scanner", "medium",
       r"\b(?:sqlmap|nikto|nmap|masscan|acunetix|nessus|openvas|dirbuster|gobuster|feroxbuster|ffuf|wfuzz"
       r"|wpscan|nuclei|zgrab|hydra|havij|arachni|w3af|joomscan|whatweb|dirsearch|zmeu|l9explore)\b", "ua"),
    _r("SCAN-002", "rce", "critical", _LOG4SHELL, "headers", hints=("${",)),
    _r("SCAN-003", "rce", "critical", r"\(\)\s+\{\s*[\w:]{0,10}\s*;\s*\}\s*[;>]", "headers", hints=("()",)),
    # text for the AI that may read this log one day
    _r("AI-001", "ai", "high", AI_TEXT, "all"),
]


def match(target: str, ua: str, ref: str) -> list[tuple[Rule, str]]:
    """Every signature that fits, with the piece of text that made it fit."""
    return [*_in_target(target[:MAX_MATCH_LEN * 4]), *_in_head(ua[:4000], "ua"), *(_in_head(ref[:4000], "referer") if ref not in ("", "-") else ())]


def _scan(rules, text: str) -> list[tuple[Rule, str]]:
    low, out = text.lower(), []
    for r in rules:
        if r.hints and not any(h in low for h in r.hints):
            continue
        m = r.pattern.search(text)
        if m:
            out.append((r, m[0]))
    return out


@lru_cache(maxsize=50000)
def _in_target(target: str) -> tuple:
    return (*_scan([r for r in RULES if r.field in ("target", "all")], normalize(target)), *_scan([r for r in RULES if r.field == "raw"], target[:MAX_MATCH_LEN]))


@lru_cache(maxsize=20000)
def _in_head(text: str, field: str) -> tuple:
    if text == "-":
        return ()
    return tuple(_scan([r for r in RULES if r.field in (field, "headers", "all")], unescape_log(text)))


_AI_TEXT = re.compile(AI_TEXT, re.I)


def talks_to_ai(text: str) -> str:
    """The same search in a name at a login or in the name of a file, where the words are often joined by - or _."""
    m = _AI_TEXT.search(text) or _AI_TEXT.search(re.sub(r"[-_+.]", " ", text)) if len(text) > 12 else None
    return m[0] if m else ""


_ABSOLUTE = re.compile(r"[A-Za-z][A-Za-z0-9+.-]*://[^/?#]*")


@lru_cache(maxsize=50000)
def path_of(target: str) -> str:
    if not target.startswith("/"):
        m = _ABSOLUTE.match(target)
        target = target[m.end():] or "/" if m else target
    return target.partition("?")[0].partition("#")[0]
