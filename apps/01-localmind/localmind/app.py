"""LocalMind web application."""
from __future__ import annotations

import asyncio
import json
import os
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field

from ai_core import webapp
from ai_core.core import Core

from . import APP, __version__, mcp_app
from .ask import ask
from .documents import MAX_BYTES, Documents
from .night import Night

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
DEFAULT_MINUTES = {"ask": 5, "night": 10}   # minutes saved per useful answer / per document read at night


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    lang: str = "ja"
    history: list[dict] = []
    use_docs: bool = True
    confirmed: bool = False


class LevelIn(BaseModel):
    level: str


class UsefulIn(BaseModel):
    id: str = Field(min_length=8, max_length=64)
    useful: bool = True


class NightIn(BaseModel):
    lang: str = "ja"
    docs: list[int] | None = None
    resume: int | None = None


class ScheduleIn(BaseModel):
    enabled: bool
    at: str
    lang: str = "ja"


class ConfirmIn(BaseModel):
    confirmed: bool


def create_app(autostart: bool = True) -> FastAPI:
    core = Core(APP)
    docs = Documents()
    night = Night(core, docs)
    mcp = mcp_app.create(core, docs)
    mcp_http = mcp.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)

    @asynccontextmanager
    async def lifespan(_app):
        async def clock():
            while True:
                await asyncio.to_thread(night.tick)
                await asyncio.sleep(20)
        async with mcp.session_manager.run():
            if autostart:
                await asyncio.to_thread(core.autostart)
            ticker = asyncio.create_task(clock())
            yield
            ticker.cancel()
        night.stop()
        core.close()

    app = FastAPI(title="LocalMind", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.docs, app.state.night = core, docs, night

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(docs.path.parent),
                "max_mb": MAX_BYTES // 1024 ** 2}

    # -- documents -------------------------------------------------------------
    @app.get("/api/docs")
    def docs_list():
        return docs.list()

    @app.post("/api/docs")
    async def docs_add(file: UploadFile = File(...)):
        raw = await file.read(MAX_BYTES + 1)
        return await asyncio.to_thread(docs.add, file.filename or "document", raw)

    @app.post("/api/docs/samples")
    def docs_samples():
        docs.load_samples()
        return docs.list()

    @app.get("/api/docs/{doc_id}")
    def docs_get(doc_id: int):
        return docs.get(doc_id, full=True)

    @app.put("/api/docs/{doc_id}")
    def docs_level(doc_id: int, body: LevelIn):
        return docs.set_level(doc_id, body.level)

    @app.delete("/api/docs/{doc_id}")
    def docs_delete(doc_id: int):
        docs.delete(doc_id)
        return docs.list()

    # -- questions -------------------------------------------------------------
    @app.post("/api/ask")
    def api_ask(body: AskIn):
        def lines():
            for event in ask(core, docs, body.question, body.lang, body.history, body.use_docs, body.confirmed):
                yield json.dumps(event, ensure_ascii=False) + "\n"
        return StreamingResponse(lines(), media_type="application/x-ndjson")

    @app.post("/api/useful")
    def useful(body: UsefulIn):
        """Savings are only counted when a person says that the answer helped."""
        if body.useful:
            core.store.add_saving(APP, "ask", minutes("ask"), body.id)
        else:
            core.store.remove_saving(APP, "ask", body.id)
        return {"useful": body.useful, "minutes": minutes("ask")}

    # -- night -------------------------------------------------------------------
    @app.get("/api/night")
    def night_state():
        return {"progress": night.progress, "schedule": night.schedule(), "reports": night.reports()}

    @app.post("/api/night")
    def night_start(body: NightIn):
        return {"report": night.start(body.lang, body.docs, body.resume)}

    @app.post("/api/night/stop")
    def night_stop():
        night.stop()
        return {"ok": True}

    @app.put("/api/night/schedule")
    def night_schedule(body: ScheduleIn):
        return night.set_schedule(body.enabled, body.at, body.lang)

    @app.get("/api/night/{report_id}")
    def night_report(report_id: int):
        return night.report(report_id)

    @app.put("/api/night/{report_id}")
    def night_confirm(report_id: int, body: ConfirmIn):
        report = night.confirm(report_id, body.confirmed)
        ref = f"report-{report_id}"
        if body.confirmed:
            core.store.add_saving(APP, "night", minutes("night"), ref, count=len(report["docs"]))
        else:
            core.store.remove_saving(APP, "night", ref)
        return report

    @app.delete("/api/night/{report_id}")
    def night_delete(report_id: int):
        night.delete(report_id)
        return {"ok": True}

    app.mount("/mcp", mcp_http)
    webapp.dress(app, core, HERE, LOCALES)
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8765")))
    return app
