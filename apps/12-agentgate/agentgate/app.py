"""AgentGate web application."""
from __future__ import annotations

import asyncio
import json
import os
import re
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, Header
from fastapi.responses import Response
from pydantic import BaseModel, Field

from ai_core import i18n, webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.paths import data_dir
from ai_core.server import STATUS

from . import APP, __version__, drills, export, mcp_app
from .gate import CLASSES, HOURS, Gate
from .office import KEY as OFFICE
from .office import Office
from .planner import Planner
from .toolbox import Toolbox, clean

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
# minutes that the same work takes by hand (assumed; can be changed on the savings page)
DEFAULT_MINUTES = {"op_read": 2, "op_act": 4}
STATUS.update(request_missing=404, run_missing=404, tool_missing=404, not_waiting=409, content_changed=409, stamp_missing=409, stopped_now=409, tool_changed=409,
              pin_wrong=403, pin_locked=403, cannot_undo=409, record_broken=409, app_stopped=503)
Pin = Header(default="", alias="X-Pin", max_length=12)


class SayIn(BaseModel):
    words: str = Field(min_length=1, max_length=1000)
    lang: str = Field(default="ja", pattern=r"^[A-Za-z-]{2,8}$")


class AskIn(BaseModel):
    app: str = Field(max_length=80)
    tool: str = Field(max_length=80)
    args: dict = {}
    why: str = Field(default="", max_length=300)
    run: int | None = None
    lang: str = Field(default="ja", pattern=r"^[A-Za-z-]{2,8}$")


class StampIn(BaseModel):
    digest: str = Field(pattern=r"^[0-9a-f]{64}$")
    ack: bool = False


class NoteIn(BaseModel):
    note: str = Field(default="", max_length=300)


class ArgsIn(BaseModel):
    args: dict


class ReviewIn(BaseModel):
    app: str = Field(max_length=80)
    tool: str = Field(max_length=80)
    fingerprint: str = Field(pattern=r"^[0-9a-f]{64}$")
    cls: Literal["read", "write", "send", "danger"]
    free: bool = False


class SettingsIn(BaseModel):
    name: str | None = Field(default=None, max_length=40)
    domains: str | None = Field(default=None, max_length=2000)
    pin: str | None = Field(default=None, max_length=12)


class LangIn(BaseModel):
    lang: str = Field(default="ja", pattern=r"^[A-Za-z-]{2,8}$")


class ReceiptIn(BaseModel):
    receipt: str = Field(max_length=60)


def create_app(autostart: bool = True) -> FastAPI:
    core = Core(APP)
    folder = data_dir() / "agentgate"
    folder.mkdir(parents=True, exist_ok=True)
    office = Office(folder)

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    gate = Gate(folder, Toolbox(office), lambda: core.settings["extra_confidential"], lambda kind, ref: core.store.add_saving(APP, kind, minutes(kind), ref),
                lambda lang: lambda k: next((texts[x] for texts in (i18n.bundle(lang, LOCALES),) for x in (f"col.{k}", f"arg.{k}") if x in texts), k))
    planner = Planner(core)
    mcp = mcp_app.create(gate)
    mcp_http = mcp.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)

    @asynccontextmanager
    async def lifespan(_app):
        async with mcp.session_manager.run():
            if autostart:
                await asyncio.to_thread(core.autostart)
            yield
        core.close()

    app = FastAPI(title="AgentGate", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.gate, app.state.office, app.state.planner = core, gate, office, planner
    codes = {x["code"] for x in i18n.languages(LOCALES)}

    def tongue(lang: str) -> str:
        return lang if lang in codes else i18n.DEFAULT

    def approver() -> str:
        name = gate.meta("name")
        if not name:
            raise AIError("name_missing")
        return name

    async def shown(r: dict) -> dict:
        """A request as the page needs it: with the stamps, and what the tool counts as."""
        out = {k: v for k, v in r.items() if k not in ("undo", "raw")} | {"can_undo": bool(r["undo"]) and not r["undone_by"] and r["status"] == "done", "stamps": gate.stamps(r["id"])}
        try:
            tool = await gate.box.get(r["app"], r["tool"])
            out |= {"schema": tool.schema, "description": tool.description}
        except AIError:
            out |= {"schema": {}, "description": ""}
        return out

    async def full(number: int) -> dict:
        run = gate.run(number)
        return {**run, "answer": json.loads(run["answer"]) if run["answer"] else None, "requests": [await shown(r) for r in gate.requests(number)], "busy": number in working}

    working: set[int] = set()
    jobs: set[asyncio.Task] = set()

    async def carry_on(number: int) -> None:
        working.add(number)
        try:
            await gate.go_on(number)
        finally:
            working.discard(number)

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(folder), "hours": HOURS, "classes": CLASSES, "office": OFFICE,
                "mcp": f"http://127.0.0.1:{os.environ.get('GENBA_PORT', '8776')}/mcp"}

    @app.get("/api/state")
    def state():
        """Asked for every few seconds by the page: what waits, and whether the record is whole."""
        check = gate.glance()
        return {"waiting": len(gate.waiting()), "record_ok": check["ok"], "receipt": check["receipt"], "name": gate.meta("name"), "pin": gate.has_pin(), "ai": core.gateway.local_ready()}

    # -- giving a task ---------------------------------------------------------------------------------------------------
    @app.post("/api/say")
    async def say(body: SayIn):
        """One sentence -> a list of steps -> the gate. The model is asked before anything is read, and never again for this list."""
        if not core.gateway.local_ready():
            raise AIError("model_loading" if core.runtime.loading else "engine_none" if core.settings["engine"] == "none" else "no_model")
        apps, reviews, lang = await gate.box.apps(), gate.reviews(), tongue(body.lang)
        tools = {f"{a['key']}.{t.name}": t for a in apps.values() if a["running"] for t in a["tools"].values()
                 if gate.standing(t, reviews)["class"] in CLASSES}          # a tool nobody has checked does not even get to describe itself to the AI
        made = await asyncio.to_thread(planner.make, body.words, tools, lang)
        number = gate.new_run("ai", body.words, lang, made["model"])
        if not made["steps"]:
            gate._set(number, "runs", state="closed", note="no_tool")
        for s in made["steps"]:
            key, _, name = s["tool"].partition(".")
            gate.plan(number, key, name, s["args"], made["model"], s["why"])
        job = asyncio.create_task(carry_on(number))
        jobs.add(job)
        job.add_done_callback(jobs.discard)
        return {"run": number}

    @app.post("/api/ask")
    async def ask(body: AskIn):
        """Without AI: a person picks the operation. It takes the same way through the gate."""
        lang, who = tongue(body.lang), gate.meta("name")
        tool = await gate.box.get(body.app, body.tool)
        clean(tool, body.args)          # a wrong form is told at once and makes no entry
        number = body.run
        if number is None or gate.run(number)["kind"] != "manual" or gate.run(number)["state"] != "open":
            number = gate.new_run("manual", body.why, lang, who)
        r = await gate.ask(number, body.app, body.tool, body.args, who, body.why)
        return {"run": number, "request": r["id"]}

    @app.get("/api/runs")
    def runs():
        rows = gate.runs()
        by = {r["id"]: gate.requests(r["id"]) for r in rows}
        return [{k: r[k] for k in ("id", "at", "kind", "words", "who", "state", "note", "lang")} | {"steps": [{"app": x["app"], "tool": x["tool"], "status": x["status"], "class": x["class"]} for x in by[r["id"]]]} for r in rows]

    @app.get("/api/runs/{number}")
    async def run(number: int):
        return await full(number)

    @app.post("/api/runs/{number}/answer")
    async def answer(number: int):
        """The results in words, with sources, compared with the results by code."""
        r = gate.run(number)
        done = [x for x in gate.requests(number) if x["status"] == "done" and x["class"] == "read"]
        if not done:
            raise AIError("nothing_read")
        made = await asyncio.to_thread(planner.answer, r["words"], done, r["lang"])
        gate._set(number, "runs", answer=json.dumps(made, ensure_ascii=False))
        return await full(number)

    @app.post("/api/runs/{number}/close")
    def close(number: int, pin: str = Pin):
        gate.person(pin)
        gate.run(number)
        gate.close_run(number)
        return {"ok": True}

    # -- the stamp --------------------------------------------------------------------------------------------------------
    @app.get("/api/waiting")
    async def waiting():
        return [{**await shown(r), "run_kind": gate.run(r["run"])["kind"], "words": gate.run(r["run"])["words"]} for r in gate.waiting()]

    @app.post("/api/requests/{number}/approve")
    async def approve(number: int, body: StampIn, pin: str = Pin):
        r = await gate.approve(number, body.digest, approver(), pin, body.ack)
        return await full(r["run"])

    @app.post("/api/requests/{number}/refuse")
    async def refuse(number: int, body: NoteIn):
        return await full((await gate.refuse(number, body.note))["run"])

    @app.put("/api/requests/{number}")
    async def edit(number: int, body: ArgsIn, pin: str = Pin):
        gate.person(pin)          # somebody else must not change it under the eyes of the person
        return await full((await gate.edit(number, body.args))["run"])

    @app.post("/api/requests/{number}/undo")
    async def undo(number: int, pin: str = Pin):
        r = await gate.undo(number, approver(), pin)
        return {**await full(r["run"]), "undone": r["status"] == "done", "said": r["result"] if r["status"] == "failed" else ""}

    # -- tools --------------------------------------------------------------------------------------------------------------
    @app.get("/api/tools")
    async def tools(fresh: bool = False):
        apps, reviews = await gate.box.apps(fresh), gate.reviews()
        return [{k: a[k] for k in ("key", "name", "url", "running", "error")} | {"tools": [
            {"name": t.name, "description": t.description, "schema": t.schema, "claims": t.claims, "claimed": t.claimed, "fingerprint": t.fingerprint, **gate.standing(t, reviews)}
            for t in a["tools"].values() if t.claimed != "undo"]} for a in apps.values()]

    @app.post("/api/tools/review")
    async def review(body: ReviewIn, pin: str = Pin):
        gate.person(pin)
        gate.review(await gate.box.get(body.app, body.tool, fresh=True), body.fingerprint, body.cls, body.free, approver())
        return await tools()

    # -- the record -----------------------------------------------------------------------------------------------------------
    @app.get("/api/record")
    def record(before: int | None = None):
        rows = gate.ledger.rows(100, before)
        numbers = {r["request"] for r in rows if r["request"] is not None}
        about = {n: {k: gate.request(n)[k] for k in ("app", "tool", "who", "run", "class")} for n in numbers if gate._rows("SELECT id FROM requests WHERE id=?", (n,))}
        return {"check": gate.check(), "rows": rows, "about": about}

    @app.post("/api/record/compare")
    def compare(body: ReceiptIn):
        return {"same": gate.ledger.compare(body.receipt)}

    @app.post("/api/record/reseal")
    def reseal(body: NoteIn, pin: str = Pin):
        gate.person(pin)
        if gate.check()["ok"]:
            raise AIError("record_whole")
        gate.ledger.reseal(approver(), body.note, gate.contents())
        return record()

    @app.get("/api/record/export.zip")
    def record_file():
        return Response(export.bundle(gate.ledger), media_type="application/zip", headers={"Content-Disposition": f"attachment; filename=\"record.zip\"; filename*=UTF-8''{quote(f'AgentGate_{date.today().isoformat()}.zip')}"})

    # -- trying it out ----------------------------------------------------------------------------------------------------------
    @app.post("/api/drills/{name}")
    async def drill(name: Literal["fooled", "swap", "unknown", "forge"], body: LangIn):
        if name == "forge":
            return await asyncio.to_thread(drills.forge, gate)
        return await getattr(drills, name)(gate, office, tongue(body.lang))

    @app.get("/api/office")
    def office_view(lang: str = "ja"):
        return office.view(tongue(lang))

    @app.post("/api/office/reset")
    def office_reset():
        office.reset()
        return {"ok": True}

    @app.get("/api/settings")
    def settings():
        return {"name": gate.meta("name"), "domains": gate.meta("domains"), "pin": gate.has_pin()}

    @app.put("/api/settings")
    def settings_put(body: SettingsIn, pin: str = Pin):
        first = body.name is not None and not gate.meta("name") and body.domains is None and body.pin is None
        if not first:
            gate.person(pin)
        if body.name is not None and " ".join(body.name.split()) != gate.meta("name"):
            name = " ".join(body.name.split())
            gate.ledger.add("name_set", None, name=name, before=gate.meta("name"))
            gate.set_meta("name", name)
        if body.domains is not None:
            found = [d.strip().lower().lstrip("@") for d in re.split(r"[\s,、]+", body.domains) if d.strip()]
            if any(not re.fullmatch(r"(?:[a-z0-9-]{1,63}\.)+[a-z]{2,24}", d) for d in found):
                raise AIError("bad_input", field="domains")
            gate.ledger.add("domains_set", None, domains=found)
            gate.set_meta("domains", "\n".join(found))
        if body.pin is not None:
            gate.set_pin(body.pin)
        return settings()

    app.mount("/mcp", mcp_http)
    webapp.dress(app, core, HERE, LOCALES)
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8776")))
    return app
