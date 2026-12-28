"""MCP interface for AgentGate or another MCP client: articles, the calculation behind their numbers, and the check of a sentence. Reading only."""
from __future__ import annotations

from mcp.server import MCPServer

from ai_core import registry

from . import APP, __version__
from .desk import Desk, why
from .words import words


def create(desk: Desk) -> MCPServer:
    server = MCPServer("ChartLantern", version=__version__, log_level="WARNING", instructions="Articles made from tables. Every number has a calculation and cells. Nothing can be changed from here.")

    @server.tool()
    def list_stories() -> list[dict]:
        """The articles on this PC: number, title, language, file."""
        return [{k: s[k] for k in ("id", "title", "lang", "file", "changed")} for s in desk.stories()]

    @server.tool()
    def story_numbers(story: int) -> list[dict]:
        """Every number in an article with its value, its calculation and the cells it was made of."""
        rows = desk.proof(story, words("en"))
        return [dict(zip(("block", "text", "number", "state", "value", "calculation", "cells"), r)) for r in rows[1:]]

    @server.tool()
    def check_sentence(story: int, sentence: str) -> dict:
        """Do the numbers of a sentence agree with the table of an article? The sentence has to name group and period, in the language of the article."""
        r = desk.row(story)
        _q, judge, _w = desk.tools(r)
        got = judge.check(sentence[:2000])
        return {"numbers": [{"number": n["text"], "agrees": n["status"] == "ok", "could_not_be_checked": n["status"] == "unsure", "reason": "" if n["status"] in ("ok", "skip") else why(n, words("en")), "should_be": n.get("right", "")} for n in got["numbers"] if n["status"] != "skip"], "claims_a_cause": bool(got["causes"])}

    return server


TOOLS = [{"name": "list_stories", "risk": "read"}, {"name": "story_numbers", "risk": "read"}, {"name": "check_sentence", "risk": "read"}]


def announce(port: int) -> None:
    registry.register(APP, f"http://127.0.0.1:{port}/mcp", TOOLS)
