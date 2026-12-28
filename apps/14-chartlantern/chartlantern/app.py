"""ChartLantern web application."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import re
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import HTMLResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from ai_core import i18n, webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.server import STATUS

from . import APP, __version__, mcp_app, samples
from .ai import Ask
from .desk import MAX_UPLOAD, Desk
from .words import LOCALES, words

HERE = Path(__file__).resolve().parent
# minutes that the same work takes by hand (assumed; can be changed on the savings page)
DEFAULT_MINUTES = {"story": 180, "number": 2}
STATUS.update(source_missing=404, story_missing=404, numbers_left=409, numbers_open=409, no_chapter=409)
FRAME = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff", "Referrer-Policy": "no-referrer", "Content-Security-Policy": "frame-ancestors 'self'"}


class LookIn(BaseModel):
    sheet: int = 0
    config: dict | None = None
    lang: str = Field(default="en", max_length=8)


class MakeIn(LookIn):
    source: int


class TextIn(BaseModel):
    key: str = Field(max_length=20, pattern=r"^(title|lead|c\d+\.(head|\d+))$")
    text: str = Field(max_length=4000)
    lang: str = Field(default="en", max_length=8)


class OwnIn(BaseModel):
    key: str = Field(max_length=20)
    number: str = Field(max_length=60)
    note: str = Field(max_length=600)
    lang: str = Field(default="en", max_length=8)


class ArrangeIn(BaseModel):
    order: list[str] | None = None
    on: dict[str, bool] | None = None
    author: str | None = Field(default=None, max_length=80)
    day: str | None = Field(default=None, max_length=80)
    kicker: str | None = Field(default=None, max_length=80)
    no_rows: bool | None = None


class AskIn(BaseModel):
    confirmed: bool = False
    lang: str = Field(default="en", max_length=8)


def attachment(name: str) -> dict:
    return {"Content-Disposition": f"attachment; filename=\"download\"; filename*=UTF-8''{quote(name)}", "X-Content-Type-Options": "nosniff"}


def create_app(autostart: bool = True) -> FastAPI:
    core = Core(APP)
    desk = Desk()
    ask = Ask(core, desk)
    mcp_http = (mcp := mcp_app.create(desk)).streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)

    @asynccontextmanager
    async def lifespan(_app):
        async with mcp.session_manager.run():
            if autostart:
                await asyncio.to_thread(core.autostart)
            yield
        core.close()

    app = FastAPI(title="ChartLantern", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.desk, app.state.ask = core, desk, ask
    known = {x["code"] for x in i18n.languages(LOCALES)}

    def tongue(lang: str):
        return words(lang if lang in known else "en")

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(desk.folder), "max_mb": MAX_UPLOAD // 1024 ** 2, "samples": list(samples.NAMES)}

    # -- files ---------------------------------------------------------------------------------------------------------------
    @app.post("/api/sources")
    async def upload(file: UploadFile = File(...)):
        raw = await file.read(MAX_UPLOAD + 1)
        return {"id": await asyncio.to_thread(desk.add, file.filename or "table.csv", raw)}

    @app.post("/api/samples/{name}")
    def sample(name: str):
        return {"id": desk.sample(name)}

    @app.post("/api/sources/{sid}/look")
    def look(sid: int, body: LookIn):
        return desk.look(sid, body.sheet, tongue(body.lang), body.config)

    # -- articles --------------------------------------------------------------------------------------------------------------
    @app.get("/api/stories")
    def stories():
        return desk.stories()

    @app.post("/api/stories")
    def make(body: MakeIn):
        return {"id": desk.create(body.source, body.sheet, body.config, tongue(body.lang).lang)}

    @app.get("/api/stories/{story}")
    def story_get(story: int, lang: str = "en"):
        return desk.view(story, tongue(lang))

    @app.delete("/api/stories/{story}")
    def story_delete(story: int):
        desk.delete(story)
        return {"ok": True}

    @app.put("/api/stories/{story}")
    def story_arrange(story: int, body: ArrangeIn, lang: str = "en"):
        desk.arrange(story, body.order, body.on, body.model_dump(include={"author", "day", "kicker", "no_rows"}))
        return desk.view(story, tongue(lang))

    def fresh(story: int, key: str, lang: str) -> dict:
        """The changed block, and those that lean on it (the steps of a chapter read its heading)."""
        r, ui = desk.row(story), tongue(lang)
        blocks = desk.checked(r, ui)
        near = [k for k in blocks if k == key or key.endswith(".head") and k.split(".")[0] == key.split(".")[0]]
        return {"view": desk.view(story, ui), "set": desk.sending(r, {k: blocks[k] for k in near})}

    @app.put("/api/stories/{story}/text")
    def story_text(story: int, body: TextIn):
        desk.change(story, body.key, body.text)
        return fresh(story, body.key, body.lang)

    @app.post("/api/stories/{story}/own")
    def story_own(story: int, body: OwnIn):
        desk.settle(story, body.key, body.number, body.note)
        return fresh(story, body.key, body.lang)

    @app.post("/api/stories/{story}/again")
    def story_again(story: int, lang: str = "en"):
        desk.again(story)
        return desk.view(story, tongue(lang))

    @app.get("/api/stories/{story}/page")
    def story_page(story: int, lang: str = "en"):
        return HTMLResponse(desk.html(story, tongue(lang), edit=True), headers=FRAME)

    @app.get("/api/stories/{story}/export")
    def story_export(story: int, unsure: bool = False):
        text = desk.html(story, words("en"), unsure=unsure)
        view = desk.view(story, words("en"))
        core.store.add_saving(APP, "story", minutes("story"), f"story-{story}")
        core.store.add_saving(APP, "number", minutes("number"), f"numbers-{story}", count=max(1, view["numbers"]))
        name = re.sub(r"[\\/:*?\"<>|\s]+", "_", view["blocks"]["title"]["text"])[:60].strip("_.") or "story"
        return Response(text, media_type="text/html; charset=utf-8", headers=attachment(f"{name}.html"))

    @app.get("/api/stories/{story}/numbers.csv")
    def story_numbers(story: int, lang: str = "en"):
        out = io.StringIO()
        writer = csv.writer(out)
        for row in desk.proof(story, tongue(lang)):
            writer.writerow([f"'{c}" if isinstance(c, str) and c[:1] in ("=", "+", "-", "@") else c for c in row])          # a text is no formula
        return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers=attachment(f"numbers_{story}.csv"))

    # -- AI -------------------------------------------------------------------------------------------------------------------------
    @app.post("/api/stories/{story}/draft")
    def story_draft(story: int, body: AskIn):
        desk.row(story)

        def lines():
            yield json.dumps({"type": "start", "id": uuid.uuid4().hex}) + "\n"
            try:
                for event in ask.draft(story, tongue(body.lang), body.confirmed):
                    yield json.dumps(event, ensure_ascii=False) + "\n"
            except AIError as exc:
                yield json.dumps({"type": "error", **exc.as_dict()}, ensure_ascii=False) + "\n"
        return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    app.mount("/mcp", mcp_http)
    webapp.dress(app, core, HERE, LOCALES)
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8778")))
    return app
