"""MCP interface for AgentGate or another MCP client. Reading only, and no text of any paper: states, titles and figures."""
from __future__ import annotations

from mcp.server import MCPServer

from ai_core import registry

from . import APP, NAME, __version__, plan, topics
from .desk import Desk


def create(desk: Desk) -> MCPServer:
    server = MCPServer(NAME, version=__version__, log_level="WARNING", instructions="State of security questionnaires and of the self-check of a company. It gives figures and titles, never the text of a paper, and it does not say whether a company is secure.")

    def pick(form: int) -> dict | None:
        """The questionnaire with this number; without one the newest that has not been sent, otherwise the self-check."""
        every = [f for p in desk.projects() for f in desk.forms(p["id"])]
        return next((f for f in every if f["id"] == form), None) if form else next((f for f in every if f["kind"] == "file" and not f["sent"]), every[0] if every else None)

    @server.tool()
    def assessment_status(form: int = 0) -> dict:
        """How many questions of a questionnaire are answered, and for how many the papers hold evidence. Without a number: the newest open one."""
        f = pick(form)
        if f is None:
            return {"error": "not found"}
        items, found, said = desk.items(f["id"]), desk.findings(f["id"]), desk.answers(f["id"])
        states = [(said.get(x["key"]) or {}).get("state", "") for x in items]
        groups = [x["draft"]["group"] for x, s in zip(found, states) if not s]
        return {"id": f["id"], "kind": f["kind"], "due": f["due"], "questions": len(items), "answered": sum(bool(s) for s in states), "ready_to_confirm": groups.count("ready"), "needs_a_look": groups.count("look"), "no_evidence": groups.count("none"),
                "evidence_complete": sum(x["status"] == "met" for x in found), "evidence_partly": sum(x["status"] == "partly" for x in found)}

    @server.tool()
    def open_checks(form: int = 0, limit: int = 20) -> list[dict]:
        """What is still missing, in the order of the plan: number, topic and what is missing (codes, no text from papers)."""
        f = pick(form)
        if f is None:
            return []
        items, found, p = desk.items(f["id"]), desk.findings(f["id"]), desk.project(f["project"])
        order = plan.tasks(items, found, desk.answers(f["id"]), desk.day(p["id"]), p["hours"])
        return [{"check": items[n]["no"], "title": topics.about(found[n]["topic"])["title"].get("en", ""), "found": found[n]["status"], "missing": [w[0] for w in found[n]["why"]]} for n in [n for t in order for n in t["items"]][:max(1, min(limit, 200))]]

    return server


TOOLS = [{"name": "assessment_status", "risk": "read"}, {"name": "open_checks", "risk": "read"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
