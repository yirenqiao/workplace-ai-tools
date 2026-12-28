"""MCP interface for AgentGate or another MCP client: numbers only. No addresses, no answers of a server, and no way to start an attack."""
from __future__ import annotations

from mcp.server import MCPServer

from ai_core import registry

from . import APP, __version__
from .desk import Desk


def create(desk: Desk) -> MCPServer:
    server = MCPServer("FlawLantern", version=__version__, log_level="WARNING", instructions="Results of vulnerability checks as numbers. It cannot start a check, and it never gives addresses or contents.")

    @server.tool()
    def report_status() -> list[dict]:
        """Per report: how many weak points are real, need a person, or were false alarms, and how many have to be repaired at once."""
        return [{"report": r["id"], "sample": r["source"].startswith("sample"), "alerts": r["counts"]["alerts"], "places": r["counts"]["places"], "real": r["counts"]["real"], "needs_a_person": r["counts"]["unsure"], "false_alarms": r["counts"]["false"], "repair_now": r["counts"]["now"], "repair_this_month": r["counts"]["month"]} for r in desk.reports()]

    @server.tool()
    def practice_status() -> list[dict]:
        """The ten holes of the practice shop: did the attack get through, did the watch notice, is it repaired and tested again."""
        return [{"hole": x["code"], "attack_got_through": x["through"], "watch": x["sight"], "repaired": x["fixed"], "attack_after_repair_got_through": x["again"]["through"] if x["again"] else None} for x in desk.lessons()]

    return server


TOOLS = [{"name": "report_status", "risk": "read"}, {"name": "practice_status", "risk": "read"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
