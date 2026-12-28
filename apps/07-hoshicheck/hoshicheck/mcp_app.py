"""MCP interface for AgentGate or another MCP client. Reading only, and no text of any paper: titles, states and figures."""
from __future__ import annotations

from mcp.server import MCPServer

from ai_core import registry

from . import APP, __version__, plan
from .desk import Desk


def create(desk: Desk) -> MCPServer:
    server = MCPServer("HoshiCheck", version=__version__, log_level="WARNING", instructions="State of the self-assessment for ★3 of the SCS evaluation scheme. It gives figures and titles, never the text of a paper, and it does not say whether a company passes.")

    def pick(project: int) -> dict | None:
        return next((p for p in desk.projects() if not project or p["id"] == project), None)

    @server.tool()
    def assessment_status(project: int = 0) -> dict:
        """How many of the checks are decided, and how many have evidence in the papers. Without a number: the newest assessment."""
        p = pick(project)
        if p is None:
            return {"error": "not found"}
        found, said = desk.findings(p["id"]), desk.answers(p["id"])
        states = [(said.get(k) or {}).get("state", "") for k in found]
        return {"id": p["id"], "sample": p["sample"], "checks": len(found), "met": states.count("ok"), "not_met": states.count("ng"), "not_applicable": states.count("out"), "undecided": states.count(""),
                "evidence_complete": sum(f["status"] == "met" for f in found.values()), "evidence_partly": sum(f["status"] == "partly" for f in found.values())}

    @server.tool()
    def open_checks(project: int = 0, limit: int = 20) -> list[dict]:
        """What is still open, in the order of the plan: number, short title and what is missing (codes, no text from papers)."""
        p = pick(project)
        if p is None:
            return []
        checks, found, said = desk.sheet()["checks"], desk.findings(p["id"]), desk.answers(p["id"])
        order = plan.tasks(checks, found, said, desk.day(p["id"]), p["hours"])
        keys = [k for t in order for k in t["keys"]][:max(1, min(limit, 107))]
        return [{"check": k, "title": plan.about(k)["title"].get("ja", ""), "found": found[k]["status"], "missing": [w[0] for w in found[k]["why"]]} for k in keys]

    return server


TOOLS = [{"name": "assessment_status", "risk": "read"}, {"name": "open_checks", "risk": "read"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
