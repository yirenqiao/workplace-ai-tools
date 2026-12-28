"""InsightDesk AI web application."""
from __future__ import annotations

import asyncio
import os
import uuid
from collections import OrderedDict
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ai_core import webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.files import MAX_BYTES
from ai_core.server import STATUS

from . import APP, __version__, calculate, cleaning, export, mcp_app, roles, samples
from . import plan as planning
from .report import Reports
from .tables import LOCALES, Tables, names
from .values import SIGNS

HERE = Path(__file__).resolve().parent
# minutes saved: a figure that somebody would have put together by hand / a table made ready / a monthly report
DEFAULT_MINUTES = {"figure": 10, "cleaned": 15, "monthly": 60}
STATUS.update(set_missing=404, report_missing=404, upload_missing=404)
EXCEL = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class PlanIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    set_id: int | None = None
    lang: str = "en"


class RunIn(BaseModel):
    plan: dict
    lang: str = "en"
    meanings: list[dict] = []


class WordIn(BaseModel):
    word: str = Field(min_length=1, max_length=40)
    target: dict | None = None


class SqlIn(BaseModel):
    sql: str = Field(min_length=1, max_length=20_000)


class UsefulIn(BaseModel):
    id: str = Field(min_length=8, max_length=64)
    useful: bool = True


class SaveIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    plan: dict


class SetIn(BaseModel):
    level: str | None = None
    metrics: list[dict] | None = None
    currency: str | None = None


class CleanIn(BaseModel):
    sheet: int = 0
    skip: list[str] = []


class StoreIn(CleanIn):
    name: str = Field(default="", max_length=60)
    append_to: int | None = None


class ReportIn(BaseModel):
    set_id: int
    month: str
    lang: str = "en"


class EditIn(BaseModel):
    summary: list[str] | None = None
    guesses: list[dict] | None = None
    confirmed: bool | None = None


def create_app(autostart: bool = True) -> FastAPI:
    core = Core(APP)
    tables = Tables()
    reports = Reports(core, tables, LOCALES)
    uploads: OrderedDict[str, dict] = OrderedDict()       # files that were read but not stored yet; only in memory
    mcp = mcp_app.create(core, tables)
    mcp_http = mcp.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)

    @asynccontextmanager
    async def lifespan(_app):
        async with mcp.session_manager.run():
            if autostart:
                await asyncio.to_thread(core.autostart)
            yield
        core.close()

    app = FastAPI(title="InsightDesk AI", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.tables, app.state.reports = core, tables, reports

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    def fiscal() -> int:
        return core.settings["fiscal_start"]

    def public(item: dict, lang: str = "en") -> dict:
        called = names(item, lang)
        return {**item, "metrics": [{**m, "label": called[m["id"]]} for m in item["metrics"]]}

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(tables.path.parent), "max_mb": MAX_BYTES // 1024 ** 2,
                "today": date.today().isoformat(), "samples": any(t["sample"] for t in tables.list()), "currencies": SIGNS}

    # -- questions ------------------------------------------------------------------------
    @app.post("/api/plan")
    def api_plan(body: PlanIn):
        """What would be calculated. Nothing is calculated before the person has seen this."""
        made = planning.make(core.gateway, body.question.strip(), tables, date.today(), fiscal(), body.set_id, core.settings["engine"] != "none")
        return {**made, "id": uuid.uuid4().hex}

    @app.post("/api/run")
    def api_run(body: RunIn):
        item = tables.get(int(body.plan.get("set_id") or 0))
        plan = planning.check(body.plan, item)
        for m in body.meanings[:10]:        # the person has seen and accepted what the AI made of these words
            if m.get("by") == "ai" and isinstance(m.get("word"), str) and 0 < len(m["word"]) <= 40 and planning.valid_target(m.get("target"), item):
                tables.learn(item["id"], m["word"], m["target"])
        return {"plan": plan, **calculate.run(plan, item, tables, names(item, body.lang), fiscal())}

    @app.post("/api/sql")
    def api_sql(body: SqlIn):
        """The person changed the SQL. It runs on a connection that cannot write."""
        columns, rows = tables.run(body.sql, 1001)
        return {"columns": columns, "rows": rows[:1000], "more": len(rows) > 1000}

    @app.post("/api/export")
    def api_export(body: RunIn):
        item = tables.get(int(body.plan.get("set_id") or 0))
        plan = planning.check(body.plan, item)
        result = calculate.run(plan, item, tables, names(item, body.lang), fiscal())
        return Response(export.result_file(result, plan, body.lang, LOCALES), media_type=EXCEL, headers={"Content-Disposition": 'attachment; filename="result.xlsx"'})

    @app.post("/api/useful")
    def useful(body: UsefulIn):
        if body.useful:
            core.store.add_saving(APP, "figure", minutes("figure"), body.id)
        else:
            core.store.remove_saving(APP, "figure", body.id)
        return {"useful": body.useful, "minutes": minutes("figure")}

    @app.get("/api/saved")
    def saved():
        return tables.saved()

    @app.post("/api/saved")
    def saved_add(body: SaveIn):
        item = tables.get(int(body.plan.get("set_id") or 0))
        return tables.save(body.name, item["id"], planning.check(body.plan, item))

    @app.delete("/api/saved/{saved_id}")
    def saved_remove(saved_id: int):
        return tables.unsave(saved_id)

    # -- tables -----------------------------------------------------------------------------
    @app.get("/api/sets")
    def sets(lang: str = "en"):
        return [public(t, lang) for t in tables.list()]

    @app.get("/api/sets/{set_id}")
    def set_one(set_id: int, lang: str = "en"):
        item = tables.get(set_id)
        values = {c["name"]: tables.values(item, c["name"])[:500] for c in item["columns"] if c["kind"] == "text"}
        return {**public(item, lang), "words": tables.words(set_id), "preview": tables.preview(item), "values": values}

    @app.put("/api/sets/{set_id}")
    def set_change(set_id: int, body: SetIn):
        return public(tables.update(set_id, body.level, body.metrics, body.currency))

    @app.put("/api/sets/{set_id}/words")
    def set_words(set_id: int, body: WordIn):
        item = tables.get(set_id)
        if body.target is not None and not planning.valid_target(body.target, item):
            raise AIError("bad_input")
        return tables.learn(set_id, body.word, body.target)

    @app.delete("/api/sets/{set_id}")
    def set_delete(set_id: int):
        tables.delete(set_id)
        return {"ok": True}

    def remember(name: str, raw: bytes) -> dict:
        token = uuid.uuid4().hex
        uploads[token] = {"name": name, "sheets": cleaning.read(name, raw)}
        while len(uploads) > 5:
            uploads.popitem(last=False)
        return show(token, 0, [])

    def show(token: str, sheet: int, skip: list[str]) -> dict:
        upload = uploads.get(token)
        if upload is None or not 0 <= sheet < len(upload["sheets"]):
            raise AIError("upload_missing")
        table = cleaning.clean(upload["sheets"][sheet], skip)
        same = [{"id": t["id"], "name": t["name"]} for t in tables.list() if {(c["name"], c["kind"]) for c in t["columns"]} == {(c["name"], c["kind"]) for c in table["columns"]}]
        raw = [["" if c is None else str(c)[:60] for c in r] for r in upload["sheets"][sheet]["rows"][:14]]
        return {"token": token, "file": upload["name"], "sheets": [s["name"] for s in upload["sheets"]], "sheet": sheet, "skip": skip, "raw": raw, "count": len(table["rows"]), "same": same,
                "optional": cleaning.OPTIONAL, "columns": [{**c, "money": c["kind"] == "number" and roles.is_money(c["name"])} for c in table["columns"]], **{k: table[k] for k in ("fixes", "totals", "notes", "currency")}, "rows": table["rows"][:30]}

    @app.post("/api/files")
    async def file_read(file: UploadFile = File(...)):
        raw = await file.read(MAX_BYTES + 1)
        return await asyncio.to_thread(remember, Path((file.filename or "table").replace("\\", "/")).name, raw)

    @app.get("/api/practice.xlsx")
    def practice():
        """A file to practise with, as untidy as the ones that are really sent around."""
        _, raw = samples.practice_file(date.today())
        return Response(raw, media_type=EXCEL, headers={"Content-Disposition": 'attachment; filename="practice.xlsx"'})

    @app.post("/api/practice")
    def practice_read():
        return remember(*samples.practice_file(date.today()))

    @app.post("/api/files/{token}/clean")
    def file_clean(token: str, body: CleanIn):
        return show(token, body.sheet, body.skip)

    @app.post("/api/files/{token}/store")
    def file_store(token: str, body: StoreIn):
        view = show(token, body.sheet, body.skip)
        table = cleaning.clean(uploads[token]["sheets"][body.sheet], body.skip)
        info = {"file": view["file"], "fixes": table["fixes"], "totals": table["totals"], "notes": table["notes"], "currency": table["currency"] or core.settings["currency"]}
        item = tables.append(body.append_to, table["columns"], table["rows"], info) if body.append_to else tables.add(body.name or Path(view["file"]).stem, table["columns"], table["rows"], info)
        uploads.pop(token, None)
        if table["fixes"]:
            core.store.add_saving(APP, "cleaned", minutes("cleaned"), f"{token}")
        return public(item)

    @app.post("/api/samples")
    def samples_again(reset: bool = False):
        tables.reset() if reset else tables.load_samples()
        return {"ok": True}

    @app.delete("/api/samples")
    def samples_remove():
        for t in tables.list():
            if t["sample"]:
                tables.delete(t["id"])
        return {"ok": True}

    # -- monthly report ---------------------------------------------------------------------------
    @app.get("/api/reports")
    def report_list():
        return reports.list()

    @app.post("/api/reports")
    def report_new(body: ReportIn):
        return reports.create(body.set_id, body.month, body.lang, date.today(), fiscal())

    @app.get("/api/reports/{report_id}")
    def report_one(report_id: int):
        return reports.get(report_id)

    @app.post("/api/reports/{report_id}/write")
    def report_write(report_id: int):
        return reports.write(report_id)

    @app.put("/api/reports/{report_id}")
    def report_edit(report_id: int, body: EditIn):
        done = reports.edit(report_id, body.summary, body.guesses, body.confirmed)
        if body.confirmed is True:
            core.store.add_saving(APP, "monthly", minutes("monthly"), f"report-{report_id}-{done['created']}")
        elif body.confirmed is False:
            core.store.remove_saving(APP, "monthly", f"report-{report_id}-{done['created']}")
        return {**done, "minutes": minutes("monthly")}

    @app.get("/api/reports/{report_id}/file.xlsx")
    def report_excel(report_id: int):
        r = reports.get(report_id)
        return Response(export.report_file(r, LOCALES), media_type=EXCEL, headers={"Content-Disposition": f'attachment; filename="report-{r["month"]}.xlsx"'})

    @app.delete("/api/reports/{report_id}")
    def report_delete(report_id: int):
        reports.delete(report_id)
        return {"ok": True}

    app.mount("/mcp", mcp_http)
    webapp.dress(app, core, HERE, LOCALES)
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8768")))
    return app
