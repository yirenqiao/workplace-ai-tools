"""FlawLantern web application. No request to this app can name a target: the models below refuse every field they do not know."""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, ConfigDict, Field

from ai_core import webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.server import STATUS

from . import APP, __version__, mcp_app, report, watch
from .ai import Ask
from .checks import CHECKS
from .desk import FIELDS, Desk
from .words import say
from .zap import MAX_BYTES

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
# minutes that the same work takes by hand (assumed; can be changed on the savings page)
DEFAULT_MINUTES = {"alert_sorted": 5, "report_written": 120}
STATUS.update(lesson_missing=404, report_missing=404, finding_missing=404, report_twice=409, lab_busy=409, docker_off=409, sentinel_gone=502, sentinel_refused=502, range_gone=502, docker_failed=502)
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class RepairIn(Strict):
    on: bool


class DecideIn(Strict):
    verdict: str | None = Field(default=None, max_length=10)
    note: str | None = Field(default=None, max_length=1000)


class TextIn(Strict):
    text: str = Field(max_length=6000)


class AskIn(Strict):
    confirmed: bool = False
    lang: str = Field(default="en", max_length=5)
    text: str = Field(default="", max_length=6000)


def attachment(name: str) -> dict:
    return {"Content-Disposition": f"attachment; filename=\"download\"; filename*=UTF-8''{quote(name)}"}


def create_app(autostart: bool = True) -> FastAPI:
    core = Core(APP)
    desk = Desk()
    ask = Ask(core, desk)
    mcp = mcp_app.create(desk)
    mcp_http = mcp.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)

    @asynccontextmanager
    async def lifespan(_app):
        async with mcp.session_manager.run():
            if autostart:
                await asyncio.to_thread(core.autostart)
            yield
        await asyncio.to_thread(desk.close)
        core.close()

    app = FastAPI(title="FlawLantern", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.desk, app.state.ask = core, desk, ask

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(desk.folder), "max_mb": MAX_BYTES // 1024 ** 2, "fields": FIELDS, "sentinel_port": watch.port()}

    # -- the practice shop ---------------------------------------------------------------------------------------------
    @app.get("/api/dojo")
    def dojo():
        return {"lessons": desk.lessons(), "sentinel": desk.sentinel.status(), "log": str(desk.range.log)}

    @app.post("/api/dojo/all")
    def attack_all():
        desk.attack_all()
        return dojo()

    @app.post("/api/dojo/restart")
    def restart():
        desk.restart()
        return dojo()

    @app.get("/api/dojo/{code}")
    def lesson(code: str):
        return desk.lesson(code) | {"sentinel": desk.sentinel.status()}

    @app.post("/api/dojo/{code}/attack")
    def attack(code: str):
        return desk.attack(code) | {"sentinel": desk.sentinel.status()}

    @app.post("/api/dojo/{code}/repair")
    def repair(code: str, body: RepairIn):
        return desk.repair(code, body.on) | {"sentinel": desk.sentinel.status()}

    @app.post("/api/sentinel")
    def sentinel_on():
        desk.watched(True)
        return {"sentinel": desk.sentinel.status()}

    @app.delete("/api/sentinel")
    def sentinel_off():
        desk.watched(False)
        return {"sentinel": desk.sentinel.status()}

    # -- reports of scanners ---------------------------------------------------------------------------------------------
    @app.get("/api/reports")
    def reports():
        return desk.reports()

    @app.post("/api/reports")
    async def reports_add(file: UploadFile = File(...)):
        raw = await file.read(MAX_BYTES + 1)
        rid = await asyncio.to_thread(desk.add, Path((file.filename or "report").replace("\\", "/")).stem, raw)
        c = (await asyncio.to_thread(desk.report, rid))["counts"]
        core.store.add_saving(APP, "alert_sorted", minutes("alert_sorted"), f"report-{desk._row(rid)['sha'][:16]}", c["places"])
        return {"id": rid}

    @app.get("/api/reports/{rid}")
    def report_get(rid: int, lang: str = "en"):
        d = desk.report(rid)
        return d | {"draft": report.draft(d, lang)}

    @app.delete("/api/reports/{rid}")
    def report_remove(rid: int):
        desk.remove(rid)
        return {"ok": True}

    @app.get("/api/reports/{rid}/findings/{key}")
    def finding(rid: int, key: str):
        return desk.finding(rid, key)

    @app.put("/api/reports/{rid}/findings/{key}")
    def decide(rid: int, key: str, body: DecideIn):
        return desk.decide(rid, key, body.verdict, body.note)

    @app.put("/api/reports/{rid}/summary")
    def summary(rid: int, body: TextIn, lang: str = "en"):
        desk.summary(rid, "".join(ch for ch in body.text.replace("\r\n", "\n") if ch in "\n\t" or ord(ch) >= 32))
        return report_get(rid, lang)

    @app.get("/api/reports/{rid}/word")
    def report_word(rid: int, lang: str = "en"):
        d = desk.report(rid, full=True)
        core.store.add_saving(APP, "alert_sorted", minutes("alert_sorted"), f"report-{d['sha'][:16]}", d["counts"]["places"])
        core.store.add_saving(APP, "report_written", minutes("report_written"), f"word-{d['sha'][:16]}")
        return Response(report.word(d, desk.company(), lang), media_type=WORD, headers=attachment(say("doc.file", lang, name=d["name"], day=dt.date.today().isoformat()) + ".docx"))

    @app.get("/api/company")
    def company_get():
        return desk.company()

    @app.put("/api/company")
    def company(body: dict[str, str]):
        return desk.company(body)

    # -- Docker ----------------------------------------------------------------------------------------------------------
    @app.get("/api/lab")
    def lab():
        return desk.lab.status()

    @app.post("/api/lab")
    def lab_start():
        desk.lab.start()
        return desk.lab.status()

    @app.delete("/api/lab")
    def lab_stop():
        desk.lab.cancel()
        return desk.lab.status()

    # -- AI ----------------------------------------------------------------------------------------------------------------
    def events(source):
        def lines():
            yield json.dumps({"type": "start", "id": uuid.uuid4().hex}) + "\n"
            try:
                yield json.dumps({"type": "result", **source()}, ensure_ascii=False) + "\n"
            except AIError as exc:
                yield json.dumps({"type": "error", **exc.as_dict()}, ensure_ascii=False) + "\n"
        return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    @app.post("/api/reports/{rid}/findings/{key}/opinion")
    def opinion(rid: int, key: str, body: AskIn):
        desk.finding(rid, key)
        return events(lambda: ask.opinion(rid, key, body.lang, body.confirmed))

    @app.post("/api/reports/{rid}/polish")
    def polish(rid: int, body: AskIn):
        desk._row(rid)
        return events(lambda: ask.polish(rid, body.text or report.draft(desk.report(rid), body.lang), body.lang, body.confirmed))

    # -- samples -------------------------------------------------------------------------------------------------------------
    @app.post("/api/samples")
    def samples_again():
        desk.load_samples()
        return {"ok": True}

    @app.delete("/api/samples")
    def samples_remove():
        desk.remove_samples()
        return {"ok": True}

    app.mount("/mcp", mcp_http)
    webapp.dress(app, core, HERE, LOCALES)
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8773")))
    return app


__all__ = ["CHECKS", "create_app"]
