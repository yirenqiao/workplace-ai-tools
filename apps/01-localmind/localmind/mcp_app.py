"""MCP interface, so that AgentGate or another MCP client can use LocalMind.

An MCP client may itself be a cloud service. Therefore confidential documents are never offered
here, and answers are always written by the local model.
"""
from __future__ import annotations

from mcp.server import MCPServer

from ai_core import registry
from ai_core.core import Core

from . import APP, __version__
from .ask import ask
from .documents import Documents


def create(core: Core, docs: Documents) -> MCPServer:
    server = MCPServer("LocalMind", version=__version__, log_level="WARNING",
                       instructions="Search and ask in-house documents. Confidential documents are not available here.")

    @server.tool()
    def list_documents() -> list[dict]:
        """List the documents that can be searched (confidential ones are left out)."""
        return [{"id": d["id"], "name": d["name"], "level": d["level"]} for d in docs.list() if d["level"] != "confidential"]

    @server.tool()
    def search_documents(query: str) -> list[dict]:
        """Find passages in the in-house documents. Works without AI."""
        hits = docs.search(query, max_level="internal")
        core.store.audit(APP, "mcp_search", "none", "", "internal", 0, query, None)
        return [{"document": h["doc"], "heading": h["heading"], "text": h["text"]} for h in hits]

    @server.tool()
    def ask_documents(question: str, language: str = "en") -> dict:
        """Answer a question from the in-house documents, with sources and a check of every number."""
        answer, sources, check, error = "", [], None, None
        for e in ask(core, docs, question, language, local_only=True, max_level="internal", feature="mcp_ask"):
            if e["type"] == "delta":
                answer += e["text"]
            elif e["type"] == "sources":
                sources = [{"n": s["n"], "document": s["doc"], "heading": s["heading"], "text": s["text"]} for s in e["sources"]]
            elif e["type"] == "checked":
                check = {k: v for k, v in e.items() if k != "type"}
            elif e["type"] in ("no_ai", "not_found"):
                error = e.get("code", "not_found")
        return {"answer": answer, "sources": sources, "check": check, "error": error}

    return server


TOOLS = [{"name": "list_documents", "risk": "read"}, {"name": "search_documents", "risk": "read"},
         {"name": "ask_documents", "risk": "read"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
