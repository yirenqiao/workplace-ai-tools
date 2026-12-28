"""Evidence from the other applications of this series, over MCP, on this PC only.

The addresses come from the shared list in which every application writes itself. Nothing but 127.0.0.1 is ever contacted, and
the applications hand out only what is not confidential.
"""
from __future__ import annotations

import json
import re
from urllib.parse import urlsplit

import httpx

from ai_core import registry
from ai_core.errors import AIError

from .desk import Desk

APPS = {"shirubase": "ShiruBase", "macrorescue": "MacroRescue", "localmind": "LocalMind", "helpdesk": "HelpDesk AI"}
# what is looked up in applications that only answer questions
TOPICS = ("password", "user account request approval", "administrator rights", "confidential information", "information security policy", "responsible for security", "security incident report", "backup restore", "laptop software installation", "personal devices",
          "updates patches", "antivirus malware", "cloud services", "access review", "visitors keys server room", "security training phishing", "business continuity recovery", "emergency contacts", "suppliers", "data protection retention", "disposal of equipment", "working from home VPN")


def _local(url: str) -> str:
    parts = urlsplit(url)
    if parts.scheme != "http" or parts.hostname not in ("127.0.0.1", "localhost"):
        raise AIError("connect_refused")
    return url if url.endswith("/") else url + "/"


class Client:
    """The few lines of MCP that are needed here: the servers are stateless and answer in JSON."""

    def __init__(self, url: str):
        self.url = _local(url)
        self.http = httpx.Client(timeout=httpx.Timeout(20, connect=2), trust_env=False, headers={"Accept": "application/json, text/event-stream"})
        self._n = 0

    def call(self, tool: str, **arguments):
        self._n += 1
        try:
            r = self.http.post(self.url, json={"jsonrpc": "2.0", "id": self._n, "method": "tools/call", "params": {"name": tool, "arguments": arguments}})
            r.raise_for_status()
            result = r.json()["result"]
        except (httpx.HTTPError, ValueError, KeyError) as exc:
            raise AIError("connect_failed") from exc
        if result.get("isError"):
            raise AIError("connect_failed")
        data = result.get("structuredContent")
        if data is not None:
            return data.get("result", data) if isinstance(data, dict) and set(data) == {"result"} else data
        return json.loads(result["content"][0]["text"]) if result.get("content") else None


def apps() -> list[dict]:
    """The applications that can give evidence, and whether they are running now."""
    known, out = registry.all_apps(), []
    for app, name in APPS.items():
        running = False
        if app in known:
            try:
                with httpx.Client(timeout=1, trust_env=False) as http:
                    running = http.get(_local(known[app]["url"]).removesuffix("mcp/") + "api/languages").status_code == 200
            except (httpx.HTTPError, AIError):
                running = False
        out.append({"app": app, "name": name, "known": app in known, "running": running})
    return out


def _clean(text: str) -> str:
    return re.sub(r"[\r\x00]", "", str(text))


def _shirubase(c: Client) -> list[tuple[str, str]]:
    rules = {r["title"]: r for r in c.call("list_rules")}
    found: dict[str, dict[str, str]] = {}
    for topic in TOPICS:
        for x in c.call("find_rule", question=topic)["clauses"]:
            found.setdefault(x["document"], {})[x["clause"]] = _clean(x["text"])
    out = []
    for doc, clauses in found.items():
        title = re.sub(r"\s*[（(][^（）()]*[）)]$", "", doc)
        r = rules.get(title) or rules.get(doc) or {}
        head = [f"# {title}"] + [f"{label}: {r[k]}" for label, k in (("Document no.", "number"), ("Version", "version"), ("Owner", "owner"), ("Effective from", "valid_from")) if r.get(k)]

        def order(name: str) -> tuple:
            return tuple(int(n) for n in re.findall(r"\d+", name)[:3]) or (999,)
        body = [f"\n## {name}\n{text}" for name, text in sorted(clauses.items(), key=lambda x: order(x[0]))]
        out.append((f"{title}.md", "\n".join(head + body)))
    return out


def _manuals(c: Client, tool: str, doc: str) -> list[tuple[str, str]]:
    found: dict[str, dict[str, str]] = {}
    for topic in TOPICS:
        for x in c.call(tool, query=topic):
            found.setdefault(x[doc], {})[x["heading"]] = _clean(x["text"])
    return [(f"{re.sub(r'[.][a-z]{2,5}$', '', name)}.md", f"# {re.sub(r'[.][a-z]{2,5}$', '', name)}\n" + "\n".join(f"\n## {h or name}\n{t}" for h, t in parts.items())) for name, parts in found.items()]


def _macros(c: Client) -> list[tuple[str, str]]:
    """A password that stands in the code of a macro speaks against "stored safely". The code of the risk says so; an older version only has the sentence."""
    lines = []
    for m in c.call("list_macros"):
        for risk in (c.call("explain_macro", macro_id=m["id"]) or {}).get("risks", []):
            if risk.get("code") == "password" or "code" not in risk and re.search(r"password|パスワード|密码", risk["text"], re.I):
                lines.append(f"- The macro \"{_clean(m['title'])}\" has a password written in its code (line {', '.join(map(str, risk['lines'][:5]))}). This password is not stored safely.")
    return [("Passwords in macros.md", "# Passwords in macros (found by MacroRescue)\n\n## Where passwords are stored\n" + "\n".join(lines))] if lines else []


def fetch(desk: Desk, pid: int, app: str) -> dict:
    """Reads what an application knows and keeps it as papers with its name on them. An older copy is replaced."""
    if app not in APPS:
        raise AIError("connect_refused")
    entry = registry.all_apps().get(app)
    if not entry:
        raise AIError("connect_missing", app=APPS[app])
    client = Client(entry["url"])
    papers = {"shirubase": lambda: _shirubase(client), "macrorescue": lambda: _macros(client), "localmind": lambda: _manuals(client, "search_documents", "document"), "helpdesk": lambda: _manuals(client, "search_manuals", "manual")}[app]()
    for old in desk.papers(pid):
        if old["source"] == app:
            desk.delete_paper(pid, old["id"])
    for name, text in papers:
        desk.add_paper(pid, name, text.encode("utf-8"), source=app)
    return {"app": APPS[app], "papers": len(papers)}



