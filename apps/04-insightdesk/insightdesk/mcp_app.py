"""MCP interface for AgentGate or another MCP client. It gives out aggregated figures only, never single rows,
and nothing at all from a table that is marked confidential."""
from __future__ import annotations

from datetime import date

from mcp.server import MCPServer

from ai_core import registry
from ai_core.core import Core
from ai_core.errors import AIError

from . import APP, __version__, calculate
from . import plan as planning
from .tables import Tables



def create(core: Core, tables: Tables) -> MCPServer:
    server = MCPServer("InsightDesk AI", version=__version__, log_level="WARNING", instructions="Aggregated figures from the company's tables. Confidential tables and single rows are not available.")

    def allowed() -> list[dict]:
        return [t for t in tables.list() if t["level"] != "confidential"]

    @server.tool()
    def list_tables() -> list[dict]:
        """Names, columns and metrics of the tables that can be asked."""
        return [{"name": t["name"], "rows": t["rows"], "columns": [c["name"] for c in t["columns"]], "metrics": [planning.metric_name(m) for m in t["metrics"]]} for t in allowed()]

    @server.tool()
    def ask_figures(question: str, table: str = "") -> dict:
        """Answer a question with aggregated figures. Returns the conditions that were used, so they can be checked."""
        items = [t for t in allowed() if not table or t["name"] == table]
        if not items:
            raise AIError("set_none")
        item = planning.choose_set(question, items, tables)
        made = planning.make(core.gateway, question, tables, date.today(), core.settings["fiscal_start"], item["id"], core.gateway.local_ready())
        names = {m["id"]: planning.metric_name(m) for m in item["metrics"]}
        result = calculate.run(made["plan"], item, tables, names, core.settings["fiscal_start"])
        core.store.audit(APP, "mcp_ask", "local" if made["made_by"] == "ai" else "none", made["model"], item["level"], 0, question, None)
        return {"table": item["name"], "conditions": made["plan"], "warnings": made["notes"], "columns": [*(b["column"] for b in made["plan"]["by"]), *names_of(result)],
                "rows": [[*r["key"], *r["values"]] for r in result["rows"][:200]], "calculated_twice": result["check"]["ok"]}

    return server


def names_of(result: dict) -> list[str]:
    return [m["name"] for m in result["metrics"]]


TOOLS = [{"name": "list_tables", "risk": "read"}, {"name": "ask_figures", "risk": "read"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
