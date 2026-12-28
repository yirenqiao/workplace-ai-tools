"""Every app writes down its MCP address here, so that AgentGate can find all of them."""
from __future__ import annotations

import json

from .paths import data_dir


def _path():
    return data_dir() / "mcp-apps.json"


def all_apps() -> dict:
    try:
        data = json.loads(_path().read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def register(app: str, url: str, tools: list[dict]) -> None:
    apps = all_apps()
    apps[app] = {"url": url, "tools": tools}
    _path().write_text(json.dumps(apps, ensure_ascii=False, indent=1), encoding="utf-8")
