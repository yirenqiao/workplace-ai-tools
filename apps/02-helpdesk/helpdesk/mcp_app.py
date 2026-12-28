"""MCP interface for AgentGate or another MCP client. What people wrote is never handed out here,
because the client may be a cloud service: only manuals, and counts."""
from __future__ import annotations

from mcp.server import MCPServer

from ai_core import registry
from ai_core.core import Core
from ai_core.errors import AIError

from . import APP, __version__, triage
from .consult import alarm
from .desk import Desk


def create(core: Core, desk: Desk) -> MCPServer:
    server = MCPServer("HelpDesk AI", version=__version__, log_level="WARNING", instructions="In-house help desk: search the manuals, see how busy it is, hand in an inquiry.")

    @server.tool()
    def search_manuals(query: str) -> list[dict]:
        """Find passages in the published manuals. Works without AI."""
        core.store.audit(APP, "mcp_search", "none", "", "internal", 0, query, None)
        return [{"manual": h["doc"], "heading": h["heading"], "text": h["text"]} for h in desk.search(query, max_level="internal")]

    @server.tool()
    def helpdesk_status() -> dict:
        """How many inquiries are waiting. Numbers only, no texts and no names."""
        waiting = desk.tickets("open", limit=10_000)
        return {"new": sum(t["status"] == "new" for t in waiting), "in_progress": sum(t["status"] == "doing" for t in waiting),
                "emergencies": sum(bool(t["urgent"]) for t in waiting), "manuals": sum(m["state"] == "public" for m in desk.manuals())}

    @server.tool()
    def create_ticket(text: str) -> dict:
        """Hand in an inquiry to the help desk staff. An emergency is recognised and put on top."""
        if not text.strip() or len(text) > 4000:
            raise AIError("bad_input")
        ticket = desk.create(text.strip(), None, triage.by_rules(text))
        found = desk.find_urgent(text)
        if found:
            alarm(desk, ticket, found["kind"], "rule", found["word"])
        else:
            desk.update(ticket["id"], status="new")
        core.store.audit(APP, "mcp_ticket", "none", "", "internal", 0, text, None)
        return {"id": ticket["id"], "emergency": found["kind"] if found else None}

    return server


TOOLS = [{"name": "search_manuals", "risk": "read"}, {"name": "helpdesk_status", "risk": "read"}, {"name": "create_ticket", "risk": "write"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
