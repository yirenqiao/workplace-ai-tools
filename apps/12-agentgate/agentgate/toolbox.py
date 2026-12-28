"""Finds the tools (the sample company, and every app that wrote itself into mcp-apps.json) and calls them over MCP.

What a tool says about itself is only a claim. ``reviews`` in the gate decides what it counts as. No app is named here: a new app
appears as soon as it has registered.
"""
from __future__ import annotations

import asyncio
import json
import re
import time
from dataclasses import dataclass, field
from urllib.parse import urlparse

import httpx2
import jsonschema
from mcp import Client
from mcp.client.streamable_http import streamable_http_client
from mcp_types import Implementation

from ai_core import registry
from ai_core.errors import AIError

from . import APP, __version__
from .ledger import sha
from .office import KEY as OFFICE
from .office import TOOLS as OFFICE_TOOLS
from .office import Office, create

_NAME = re.compile(r"[A-Za-z0-9_][\w.-]{0,79}")
CLAIMS = ("risk", "undo", "preview", "to", "level")
FRESH = 10.0
CALL_SECONDS = 240


@dataclass(frozen=True)
class Tool:
    app: str
    name: str
    description: str
    schema: dict = field(hash=False)
    claims: dict = field(hash=False)

    @property
    def fingerprint(self) -> str:
        """One other letter in the description or one more argument, and the tool counts as unknown again."""
        return sha([self.app, self.name, self.description, self.schema, self.claims])

    @property
    def claimed(self) -> str:
        risk = self.claims.get("risk")
        return risk if risk in ("read", "write", "send", "danger", "undo") else ""


def local(url: str) -> bool:
    """Only programs on this PC. A tool elsewhere would be a way out of the company."""
    try:
        p = urlparse(url)
        return p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost", "::1") and not p.username and bool(p.port)
    except (ValueError, AttributeError, TypeError):
        return False


class Toolbox:
    def __init__(self, office: Office):
        self.office, self._apps, self._at, self._lock = office, {}, 0.0, asyncio.Lock()

    def _client(self, app: str, lang: str, url: str = "", seconds: float = CALL_SECONDS):
        info = Implementation(name="AgentGate", version=__version__)
        if app == OFFICE:
            return Client(create(self.office, lang), client_info=info, validate_tool_results=False, cache=None)
        # no proxy of the company between two programs on the same PC
        http = httpx2.AsyncClient(trust_env=False, timeout=httpx2.Timeout(seconds, connect=2.0))
        return Client(streamable_http_client(url, http_client=http), client_info=info, validate_tool_results=False, cache=None)

    async def _look(self, app: str, url: str, claims: list) -> dict:
        said = {c["name"]: {k: str(c[k])[:80] for k in CLAIMS if c.get(k)} for c in claims if isinstance(c, dict) and isinstance(c.get("name"), str)}
        out = {"key": app, "name": app, "url": url, "running": False, "error": "", "tools": {}}
        if app != OFFICE and not local(url):
            return {**out, "error": "not_local"}
        try:
            async with asyncio.timeout(6):
                async with self._client(app, "ja", url, 5.0) as c:
                    found = (await c.list_tools()).tools
                    out["name"] = (c.server_info.name if c.server_info else "")[:60] or app
        except Exception:  # noqa: BLE001 - not running, another program on the port, anything: no tools
            return {**out, "error": "not_running"}
        for t in found[:100]:
            if _NAME.fullmatch(t.name):
                out["tools"][t.name] = Tool(app, t.name, (t.description or "")[:2000], t.input_schema, said.get(t.name, {}))
        return {**out, "running": True}

    async def apps(self, fresh: bool = False) -> dict[str, dict]:
        async with self._lock:
            if fresh or not self._apps or time.monotonic() - self._at > FRESH:
                rows = [(k, str(v.get("url", "")), v.get("tools") if isinstance(v.get("tools"), list) else []) for k, v in registry.all_apps().items()
                        if k not in (APP, OFFICE) and _NAME.fullmatch(k) and isinstance(v, dict)]
                found = await asyncio.gather(*(self._look(*r) for r in [(OFFICE, "", OFFICE_TOOLS), *rows]))
                self._apps, self._at = {f["key"]: f for f in found}, time.monotonic()
            return self._apps

    async def get(self, app: str, name: str, fresh: bool = False) -> Tool:
        apps = await self.apps(fresh)
        if app not in apps:
            raise AIError("tool_missing", tool=f"{app} {name}")
        if not apps[app]["running"]:
            raise AIError("app_stopped", app=apps[app]["name"])
        if name not in apps[app]["tools"]:
            raise AIError("tool_missing", tool=f"{app} {name}")
        return apps[app]["tools"][name]

    async def call(self, tool: Tool, args: dict, lang: str = "ja") -> tuple[bool, object]:
        """(worked, result). The result is data and stays data."""
        url = "" if tool.app == OFFICE else self._apps[tool.app]["url"]
        async with asyncio.timeout(CALL_SECONDS + 10):
            async with self._client(tool.app, lang, url) as c:
                r = await c.call_tool(tool.name, args)
        text = "\n".join(b.text for b in r.content if getattr(b, "text", None))
        if r.is_error:
            return False, text[:4000]
        value = r.structured_content
        if isinstance(value, dict) and set(value) == {"result"}:
            value = value["result"]
        if value is None:
            try:
                value = json.loads(text)
            except ValueError:
                value = text
        return True, value


def clean(tool: Tool, args) -> dict:
    """Only arguments that the tool knows, of the right kind. ``AIError("bad_args")`` names the ones that do not fit."""
    if not isinstance(args, dict):
        raise AIError("bad_args", fields="–")
    schema = tool.schema if isinstance(tool.schema, dict) else {}
    props = schema.get("properties") or {}
    out = {}
    for k, v in args.items():
        kind = (props.get(k) or {}).get("type")
        if isinstance(v, str) and kind in ("integer", "number") and re.fullmatch(r"\s*-?[\d,，]+(?:\.\d+)?\s*", v):
            number = float(re.sub(r"[,，\s]", "", v))
            v = int(number) if number.is_integer() else number
        elif isinstance(v, str) and kind == "boolean" and v.strip().lower() in ("true", "false"):
            v = v.strip().lower() == "true"
        elif kind == "integer" and isinstance(v, float) and v.is_integer():
            v = int(v)
        out[k] = v
    wrong = sorted(set(out) - set(props)) + [k for k in schema.get("required") or [] if out.get(k) in (None, "")]
    try:
        wrong += [str(e.path[0]) if e.path else "–" for e in jsonschema.Draft202012Validator(schema).iter_errors(out) if e.validator != "required"]
    except jsonschema.exceptions.SchemaError as exc:
        raise AIError("bad_args", fields="schema") from exc
    if wrong:
        raise AIError("bad_args", fields="、".join(dict.fromkeys(wrong)))
    return out
