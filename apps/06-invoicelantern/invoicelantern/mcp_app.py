"""MCP interface for AgentGate or another MCP client: counts and sums only. Names, numbers and accounts stay here."""
from __future__ import annotations

from collections import Counter

from mcp.server import MCPServer

from ai_core import registry

from . import APP, NAME, __version__
from .check import BOUGHT
from .tray import Tray


def create(tray: Tray) -> MCPServer:
    server = MCPServer(NAME, version=__version__, log_level="WARNING", instructions="How many documents have come in, how many are waiting for a person, and monthly sums. It never gives names of suppliers, bank accounts or texts of documents.")

    @server.tool()
    def paper_status() -> dict:
        """How many documents there are, by kind and state, and how many places a person still has to look at."""
        all_ = [p for p in tray.all()]
        return {"papers": len(all_), "kinds": dict(Counter(p.get("type", "") for p in all_ if p.get("type"))), "finished": sum(bool(p["done"]) for p in all_), "waiting_to_be_read": sum(p["state"] in ("waiting", "reading") for p in all_),
                "places_to_look_at": sum(p.get("looks", 0) for p in all_), "with_warnings": sum(bool(p.get("findings")) for p in all_)}

    @server.tool()
    def monthly_sums() -> list[dict]:
        """Sum of the finished invoices and receipts per month (by the date on the document) and currency. Credit notes are taken off."""
        sums: Counter = Counter()
        count: Counter = Counter()
        for p in tray.all():
            if p["done"] and p.get("type") in (*BOUGHT, "credit") and p.get("date") and p.get("total") is not None:
                key = (p["date"][:7], p.get("currency") or "")
                sums[key] += p["total"] * (-1 if p["type"] == "credit" else 1)
                count[key] += 1
        return [{"month": m, "currency": c, "papers": count[m, c], "total": sums[m, c] / 100} for m, c in sorted(count)]

    return server


TOOLS = [{"name": "paper_status", "risk": "read"}, {"name": "monthly_sums", "risk": "read"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
