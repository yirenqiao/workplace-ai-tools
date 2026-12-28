"""MCP interface for AgentGate or another MCP client: names, states and times. No addresses, no error texts, no settings."""
from __future__ import annotations

from datetime import datetime

from mcp.server import MCPServer

from ai_core import registry

from . import APP, __version__, report
from .desk import Desk, say


def _iso(at: float | None) -> str:
    return datetime.fromtimestamp(at).astimezone().isoformat(timespec="seconds") if at else ""


def create(desk: Desk) -> MCPServer:
    server = MCPServer("PulseWatch AI", version=__version__, log_level="WARNING", instructions="Which systems run, which have stopped, and what kind of change came before. Causes are guesses unless confirmed is true.")

    @server.tool()
    def system_status() -> list[dict]:
        """Every watched system: up, slow, down, paused or not looked at yet, and since when."""
        return [{"name": say(m["name"]), "state": "paused" if m["paused"] else m["state"].get("status", "waiting"), "since": _iso(m["state"].get("since")), "sample": bool(m["demo"])} for m in desk.monitors()]

    @server.tool()
    def recent_outages(limit: int = 10) -> list[dict]:
        """The last outages: when, how long, and which kind of change is thought to be the cause (a guess unless confirmed)."""
        out = []
        for i in desk.incidents()[:max(1, min(limit, 50))]:
            back = desk.look_back(i["id"], report.words) if not i["cause"].get("confirmed") else None
            kind = i["cause"].get("kind", "") if back is None else back["candidates"][0]["kind"] if back["found"] else ""
            out.append({"id": i["id"], "names": [say(x["name"]) for x in i["members"]], "start": _iso(i["start"]), "end": _iso(i["end"]), "kind_of_cause": kind or "not found", "confirmed": bool(i["cause"].get("confirmed")), "sample": i["sample"]})
        return out

    @server.tool()
    def write_change(kind: str, text: str, target: str = "") -> dict:
        """Writes down that something was changed (kind: deploy, config, cert, disk, traffic, depend, network, os, job, access, other). It changes nothing in the systems themselves."""
        return {"id": desk.write_change(kind, text, target, source="hook")}

    return server


TOOLS = [{"name": "system_status", "risk": "read"}, {"name": "recent_outages", "risk": "read"}, {"name": "write_change", "risk": "write"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
