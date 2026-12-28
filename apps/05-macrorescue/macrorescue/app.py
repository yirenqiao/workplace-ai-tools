"""MacroRescue web application."""
from __future__ import annotations

import asyncio
import json
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from ai_core import webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.files import MAX_BYTES
from ai_core.server import STATUS

from . import APP, __version__, handover, mcp_app, run_old, workbook
from .ask import Ask
from .shelf import SAMPLE_DAY, Shelf
from .work import Work

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
# minutes saved: reading somebody else's code / checking old against new by eye / writing the handover document
DEFAULT_MINUTES = {"macro_read": 60, "macro_compared": 45, "macro_handover": 90}
STATUS.update(macro_missing=404, macro_not_allowed=403, macro_outside=409, macro_unsure=409)
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SHEET = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class AskIn(BaseModel):
    question: str = Field(default="", max_length=500)
    lang: str = "en"
    confirmed: bool = False


class RuleIn(BaseModel):
    key: str = Field(min_length=8, max_length=32)
    state: str = Field(max_length=10)
    memo: str = Field(default="", max_length=500)


class MacroIn(BaseModel):
    title: str | None = Field(default=None, max_length=120)
    level: str | None = None
    region: str | None = None
    allowed: bool | None = None
    notes: dict[str, str] | None = None
    rule: RuleIn | None = None


class ReadIn(BaseModel):
    read: bool = True


def attachment(name: str) -> dict:
    return {"Content-Disposition": f"attachment; filename=\"download\"; filename*=UTF-8''{quote(name)}"}


def create_app(autostart: bool = True) -> FastAPI:
    core = Core(APP)
    shelf = Shelf()
    work = Work(shelf)
    ask = Ask(core, shelf, work)
    mcp = mcp_app.create(shelf, work)
    mcp_http = mcp.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)
    busy = asyncio.Lock()          # one comparison at a time

    @asynccontextmanager
    async def lifespan(_app):
        async with mcp.session_manager.run():
            if autostart:
                await asyncio.to_thread(core.autostart)
            yield
        core.close()

    app = FastAPI(title="MacroRescue", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.shelf, app.state.work = core, shelf, work

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    def events(source):
        def lines():
            yield json.dumps({"type": "start", "id": uuid.uuid4().hex}) + "\n"
            try:
                for event in source():
                    yield json.dumps(event, ensure_ascii=False) + "\n"
            except AIError as exc:
                yield json.dumps({"type": "error", **exc.as_dict()}, ensure_ascii=False) + "\n"
        return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(shelf.folder), "max_mb": MAX_BYTES // 1024 ** 2, "excel": run_old.excel(), "sample_day": SAMPLE_DAY}

    # -- macros ----------------------------------------------------------------------------------------
    @app.get("/api/macros")
    def macros():
        return work.cards()

    @app.post("/api/macros")
    async def macro_add(file: UploadFile = File(...)):
        raw = await file.read(MAX_BYTES + 1)
        return await asyncio.to_thread(shelf.add, file.filename or "macro.xlsm", raw)

    @app.get("/api/macros/{macro_id}")
    def macro_one(macro_id: int, lang: str = "en"):
        r = work.report(macro_id, lang)
        return {**r, "runs": [] if r["locked"] else shelf.runs(macro_id), "recorded": not r["locked"] and work.has_record(shelf.get(macro_id))}

    @app.put("/api/macros/{macro_id}")
    def macro_change(macro_id: int, body: MacroIn, lang: str = "en"):
        shelf.update(macro_id, {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None})
        return work.report(macro_id, lang)

    @app.delete("/api/macros/{macro_id}")
    def macro_delete(macro_id: int):
        shelf.delete(macro_id)
        return {"ok": True}

    @app.post("/api/macros/{macro_id}/read")
    def macro_read(macro_id: int, body: ReadIn):
        shelf.get(macro_id)
        (core.store.add_saving(APP, "macro_read", minutes("macro_read"), f"read-{macro_id}") if body.read else core.store.remove_saving(APP, "macro_read", f"read-{macro_id}"))
        return {"read": body.read, "minutes": minutes("macro_read")}

    @app.post("/api/macros/{macro_id}/ask")
    def macro_ask(macro_id: int, body: AskIn):
        shelf.get(macro_id)
        if not body.question.strip():
            raise AIError("bad_input")
        return events(lambda: ask.stream(macro_id, body.question.strip(), body.lang, body.confirmed))

    @app.post("/api/macros/{macro_id}/purpose")
    def macro_purpose(macro_id: int, body: AskIn):
        shelf.get(macro_id)
        return events(lambda: ask.purpose(macro_id, body.lang, body.confirmed))

    # -- old against new ---------------------------------------------------------------------------------
    @app.post("/api/macros/{macro_id}/runs")
    async def run(macro_id: int, entry: str = Form(...), old: str = Form("file"), new: str = Form("python"), day: str = Form("", max_length=10), answers: str = Form("[]", max_length=5000),
                  before_file: UploadFile | None = File(None), old_file: UploadFile | None = File(None), new_file: UploadFile | None = File(None)):
        files = {}
        for name, f in (("before", before_file), ("old", old_file), ("new", new_file)):
            if f is not None and f.filename:
                files[name] = await f.read(MAX_BYTES + 1)
                if len(files[name]) > MAX_BYTES:
                    raise AIError("doc_too_big", mb=MAX_BYTES // 1024 ** 2)
        try:
            said = [str(a)[:500] for a in json.loads(answers)]
        except (ValueError, TypeError) as exc:
            raise AIError("bad_input") from exc
        if old not in ("file", "excel", "recorded", "none") or new not in ("python", "file", "rewritten") or old == "file" and "old" not in files or new == "file" and "new" not in files:
            raise AIError("bad_input")
        async with busy:
            done = await asyncio.to_thread(work.run, macro_id, entry, old, new, day, said, files)
        if done["compare"]:
            core.store.add_saving(APP, "macro_compared", minutes("macro_compared"), f"compared-{macro_id}")
        return done

    @app.get("/api/macros/{macro_id}/runs/{run_id}/{which}.xlsx")
    def run_file(macro_id: int, run_id: int, which: str):
        path = shelf.run_file(macro_id, run_id, which)
        return FileResponse(path, media_type=SHEET, headers=attachment(f"{shelf.get(macro_id)['title']}_{which}.xlsx"))

    @app.get("/api/macros/{macro_id}/runs/{run_id}/cells")
    def run_cells(macro_id: int, run_id: int, which: str, sheet: str, first: int = 1):
        return {"rows": workbook.rows(shelf.run_file(macro_id, run_id, which), sheet, max(1, first), region=work.region(macro_id)), "first": max(1, first)}

    # -- downloads -------------------------------------------------------------------------------------------
    @app.get("/api/macros/{macro_id}/python.zip")
    def python_zip(macro_id: int, entry: str, lang: str = "en"):
        return Response(work.package(macro_id, entry, lang), media_type="application/zip", headers=attachment(f"{shelf.get(macro_id)['title']}_python.zip"))

    @app.get("/api/macros/{macro_id}/handover")
    def handover_points(macro_id: int, lang: str = "en"):
        from .tell import Texts
        r = work.report(macro_id, lang)
        return {"open": handover.open_points(r, next(iter(shelf.runs(macro_id)), None), Texts(lang))}

    @app.get("/api/macros/{macro_id}/handover.docx")
    def handover_file(macro_id: int, lang: str = "en"):
        r = work.report(macro_id, lang)
        if r["locked"]:
            raise AIError("macro_not_allowed")
        data = handover.build(r, next(iter(shelf.runs(macro_id)), None), lang)
        core.store.add_saving(APP, "macro_handover", minutes("macro_handover"), f"handover-{macro_id}")
        return Response(data, media_type=WORD, headers=attachment(f"{r['title']}{ {'ja': '_引継書', 'zh': '_交接书'}.get(lang, ' - handover')}.docx"))

    # -- samples ---------------------------------------------------------------------------------------------------
    @app.post("/api/samples")
    def samples_again():
        shelf.load_samples()
        return {"ok": True}

    @app.delete("/api/samples")
    def samples_remove():
        shelf.remove_samples()
        return {"ok": True}

    app.mount("/mcp", mcp_http)
    webapp.dress(app, core, HERE, LOCALES)
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8769")))
    return app
