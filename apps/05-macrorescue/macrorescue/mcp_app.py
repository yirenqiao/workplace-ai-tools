"""MCP interface for AgentGate or another MCP client. Reading only: nothing is run and no file is handed out."""
from __future__ import annotations

from mcp.server import MCPServer

from ai_core import registry

from . import APP, __version__
from .shelf import Shelf
from .work import Work


def create(shelf: Shelf, work: Work) -> MCPServer:
    server = MCPServer("MacroRescue", version=__version__, log_level="WARNING", instructions="What the Excel macros of this company do, line by line, and the rules that are written in them. Confidential macros are not available.")

    def allowed() -> list[dict]:
        return [m for m in shelf.all() if m["level"] != "confidential" and m["allowed"]]

    @server.tool()
    def list_macros() -> list[dict]:
        """The macros that were handed in: number, name, size, how they are started, and whether old and new gave the same result."""
        states = {c["id"]: c["state"] for c in work.cards()}
        out = []
        for m in allowed():
            r = work.report(m["id"])
            out.append({"id": m["id"], "title": m["title"], "lines": r["lines"], "start": [e["name"] for e in r["entries"]], "compared": states[m["id"]]})
        return out

    @server.tool()
    def explain_macro(macro_id: int, procedure: str = "") -> dict:
        """What a macro does, line by line, in Japanese (written by rules, not by a model), and the business rules buried in it."""
        if macro_id not in {m["id"] for m in allowed()}:
            return {"error": "not found"}
        r = work.report(macro_id)
        procs = [p for p in r["procs"] if not procedure or p["name"] == procedure]
        return {"title": r["title"], "procedures": [{"name": p["name"], "steps": [f"{s['line']}: {'  ' * s['depth']}{s['text']}" for s in p["steps"] if s["kind"] != "quiet"]} for p in procs],
                "rules": [{"line": x["line"], "rule": x["text"], "then": x["then"], "author_note": x["comment"]} for x in r["rules"]], "risks": [{"level": x["level"], "lines": x["lines"], "text": x["text"]} for x in r["risks"]]}

    return server


TOOLS = [{"name": "list_macros", "risk": "read"}, {"name": "explain_macro", "risk": "read"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
