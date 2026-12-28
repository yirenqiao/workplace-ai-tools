"""MCP interface for AgentGate or another MCP client: numbers only. No questions and no answers."""
from __future__ import annotations

from collections import Counter

from mcp.server import MCPServer

from ai_core import registry

from . import APP, __version__
from .memory import Memory


def create(memory: Memory) -> MCPServer:
    server = MCPServer("StrataDB", version=__version__, log_level="WARNING", instructions="How much money the remembered AI answers saved, and how often an old answer was held back. It never gives questions or answers.")

    @server.tool()
    def memory_status() -> dict:
        """How many answers are remembered, how many of them are out of use because a text changed, and which engine stores them."""
        s = memory.summary()
        return {"answers": s["entries"], "in_use": s["ok"], "out_of_use": s["stale"], "engine": s["engine"]["kind"], "bytes": s["engine"]["bytes"], "sample": s["sample"]}

    @server.tool()
    def saved_last_30_days() -> dict:
        """API costs that were not spent in the last 30 days (an estimate, in the currency of the settings), with the number of answers given from memory."""
        s = memory.saved()
        return {"saved": s["amount"], "currency": s["currency"], "answers_from_memory": s["hits"], "questions": s["asked"], "seconds_not_waited": s["waited"], "models_without_price": len(s["unknown"]), "exchange_rate_per_dollar": s["rate"], "prices_checked": s["checked"]}

    @server.tool()
    def held_back() -> dict:
        """Why an answer that looked fitting was not given in the last 200 lookups: number, time, negation, words, source_changed, no_access and so on"""
        return dict(Counter(r["how"] for r in memory.log(200) if r["kind"] == "none" and r["how"]))

    return server


TOOLS = [{"name": "memory_status", "risk": "read"}, {"name": "saved_last_30_days", "risk": "read"}, {"name": "held_back", "risk": "read"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
