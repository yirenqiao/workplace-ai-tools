"""MCP interface for AgentGate or another MCP client. An agent may ask for a look at what a flow would do. It can never agree to it: that takes a person."""
from __future__ import annotations

from mcp.server import MCPServer

from ai_core import registry

from . import APP, __version__
from .desk import Desk


def create(desk: Desk) -> MCPServer:
    server = MCPServer("FlowForge AI", version=__version__, log_level="WARNING", instructions="Flows that tidy files and add up tables in one folder. You can ask for a look at what would change. Only a person in the app can agree to it and let it run.")

    @server.tool()
    def flows() -> list[dict]:
        """The flows with their kinds of steps, whether they were rehearsed, and when they are due next."""
        return [{"id": f["id"], "name": f["flow"]["name"], "steps": [s["do"] for s in f["flow"]["steps"]], "rehearsed": f["rehearsed"], "active": f["active"], "next": f["next"]} for f in desk.flows()]

    @server.tool()
    def waiting() -> list[dict]:
        """Looks that wait for a person, and how many files each would touch. File names are left out."""
        return [{"run": r["id"], "flow": r["name"], "at": r["at"], "by": r["by"], "would_do": r["counts"]} for r in desk.runs(states=("waiting",))]

    @server.tool()
    def ask_for_a_look(flow_id: int) -> dict:
        """Works out what the flow would change in the real folder, without changing anything, and puts it before a person. It runs only if that person agrees in the app."""
        r = desk.run(desk.preview(flow_id, "mcp"))
        return {"run": r["id"], "state": r["state"], "would_do": r["counts"], "error": r["error"]["code"] if r["error"] else "", "next": "a person has to agree in FlowForge AI" if r["state"] == "waiting" else ""}
    return server


TOOLS = [{"name": "flows", "risk": "read"}, {"name": "waiting", "risk": "read"}, {"name": "ask_for_a_look", "risk": "read"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
