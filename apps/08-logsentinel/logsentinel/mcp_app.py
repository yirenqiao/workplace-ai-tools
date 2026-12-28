"""MCP interface for AgentGate or another MCP client: numbers only. No addresses, no account names, no lines of the logs."""
from __future__ import annotations

from collections import Counter

from mcp.server import MCPServer

from ai_core import registry

from . import APP, __version__
from .desk import Desk


def create(desk: Desk) -> MCPServer:
    server = MCPServer("LogSentinel AI", version=__version__, log_level="WARNING", instructions="How many incidents the logs show and how many wait for a person. It never gives addresses, account names or log lines.")

    @server.tool()
    def watch_status() -> dict:
        """Incidents by result (got in, perhaps got in, worth a look, nothing got through), how many a person has not decided yet, and until when the logs reach."""
        c = Counter(i["got"] for i in desk.incidents.values())
        waiting = sum(i["got"] in ("yes", "maybe") and desk.case(k)["state"] in ("new", "working") for k, i in desk.incidents.items())
        return {"got_in": c["yes"], "perhaps_got_in": c["maybe"], "worth_a_look": c["watch"], "nothing_got_through": c["no"], "waiting_for_a_person": waiting, "files": desk.totals.get("files", 0), "lines": desk.totals.get("lines", 0), "logs_reach_until": desk.totals.get("last", "")}

    @server.tool()
    def log_review_record() -> list[dict]:
        """When a person looked at the result of the logs, over how many lines, and what the result was then."""
        return [{"at": r["at"], "lines": r["lines"], "files": r["files"], "logs_until": r["until"], "got_in": r["counts"].get("yes", 0) + r["counts"].get("maybe", 0), "nothing_got_through": r["counts"].get("no", 0)} for r in desk.reviews()]

    @server.tool()
    def log_files() -> list[dict]:
        """Per file: kind, period, how much could be read, gaps. File names are left out."""
        return [{"kind": x["info"].get("format", ""), "from": x["info"].get("first", ""), "to": x["info"].get("last", ""), "lines": x["info"].get("lines", 0), "unreadable": x["info"].get("unread", 0), "gaps": len(x["info"].get("gaps", [])), "sample": x["sample"]} for x in desk.logs()]

    return server


TOOLS = [{"name": "watch_status", "risk": "read"}, {"name": "log_review_record", "risk": "read"}, {"name": "log_files", "risk": "read"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
