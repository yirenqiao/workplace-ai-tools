"""MCP interface for AgentGate or another MCP client. Only documents that everybody may read and that are not confidential."""
from __future__ import annotations

from mcp.server import MCPServer

from ai_core import registry

from . import APP, __version__
from .ask import day_of
from .library import Library
from .search import Search


def create(library: Library, search: Search) -> MCPServer:
    server = MCPServer("ShiruBase", version=__version__, log_level="WARNING", instructions="Clauses of the company's regulations. Documents for single departments and confidential ones are not available.")

    def open_docs(day: str) -> list[dict]:
        everybody = {d["id"] for d in library.all() if d["scope"] is None and d["level"] != "confidential"}
        return [d for d in library.valid_at(library.all(), day) if d["id"] in everybody]

    @server.tool()
    def find_rule(question: str, day: str = "") -> dict:
        """The clauses that fit a question, from the versions that are valid on that day (YYYY-MM-DD, default today)."""
        when = day or day_of(question, library.today())[0]
        hits = search.run(question, open_docs(when), 5)["hits"]
        return {"valid_on": when, "clauses": [{"document": h["doc"], "number": h["number"], "clause": h["heading"], "text": h["text"], "valid_from": h["effective"]} for h in hits]}

    @server.tool()
    def list_rules() -> list[dict]:
        """Titles, numbers and versions of the regulations that are valid today."""
        return [{"title": d["title"], "number": d["number"], "version": d["version"], "owner": d["owner"], "valid_from": d["effective"]} for d in open_docs(library.today().isoformat())]

    return server


TOOLS = [{"name": "find_rule", "risk": "read"}, {"name": "list_rules", "risk": "read"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
