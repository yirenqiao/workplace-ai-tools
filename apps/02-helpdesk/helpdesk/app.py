"""HelpDesk AI web application."""
from __future__ import annotations

import asyncio
import io
import json
import os
import re
import zipfile
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from ai_core import i18n, webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.files import MAX_BYTES, read_file
from ai_core.server import STATUS

from . import APP, __version__, drafts, insight, mcp_app, triage
from .consult import NEAR, consult, reply
from .desk import CATEGORIES, TRANSITIONS, Desk, parse_manual

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
# minutes saved: a question solved without the staff / a reply started from a draft / a manual made from answers
DEFAULT_MINUTES = {"selfsolve": 10, "reply": 5, "manual_draft": 20}
STATUS.update(ticket_missing=404, manual_missing=404, ticket_changed=409, ticket_state=409)


class ConsultIn(BaseModel):
    text: str = Field(default="", max_length=4000)
    asker: int | None = None
    lang: str = "en"
    ticket: int | None = None
    calm: bool = False
    confirmed: bool = False


class SolvedIn(BaseModel):
    solved: bool


class SendIn(BaseModel):
    note: str = Field(default="", max_length=4000)


class TicketIn(BaseModel):
    version: int
    who: int | None = None
    status: str | None = None
    staff: int | None = None
    category: str | None = None
    urgent: str | None = None
    answer: str | None = Field(default=None, max_length=20_000)
    from_draft: bool = False


class DraftIn(BaseModel):
    confirmed: bool = False


class MakeIn(BaseModel):
    tickets: list[int] = Field(min_length=1, max_length=50)


class ManualIn(BaseModel):
    title: str = Field(max_length=300)
    body: str = Field(max_length=200_000)
    version: int = 0
    level: str | None = None
    merge_into: int | None = None


class CardIn(BaseModel):
    contact: dict[str, str]
    steps: dict[str, list[str]]
    tell: dict[str, list[str]]
    after: dict[str, list[str]] = {}
    words: list[str] = []


class PersonIn(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    dept: str = Field(default="", max_length=60)
    role: str


def create_app(autostart: bool = True) -> FastAPI:
    core = Core(APP)
    desk = Desk()
    mcp = mcp_app.create(core, desk)
    mcp_http = mcp.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)

    @asynccontextmanager
    async def lifespan(_app):
        async def warm():
            """Whenever a model has been started, it reads the fixed instructions once in the background."""
            known = ""
            while True:
                current = core.runtime.model_id if core.gateway.local_ready() else ""
                if current != known:
                    known = current
                    if current:
                        await asyncio.to_thread(triage.warm_up, core.runtime)
                await asyncio.sleep(2)
        async with mcp.session_manager.run():
            if autostart:
                await asyncio.to_thread(core.autostart)
            task = asyncio.create_task(warm())
            yield
            task.cancel()
        core.close()

    app = FastAPI(title="HelpDesk AI", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.desk = core, desk

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    def ndjson(events):
        return StreamingResponse((json.dumps(e, ensure_ascii=False) + "\n" for e in events), media_type="application/x-ndjson")

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(desk.path.parent), "max_mb": MAX_BYTES // 1024 ** 2,
                "categories": CATEGORIES, "transitions": {k: sorted(v) for k, v in TRANSITIONS.items()}, "samples": desk.has_samples()}

    @app.get("/api/pulse")
    def pulse():
        return desk.pulse()

    # -- people and samples -------------------------------------------------------------
    @app.get("/api/people")
    def people():
        return desk.people()

    @app.post("/api/people")
    def people_add(body: PersonIn):
        return desk.add_person(body.name, body.dept, body.role)

    @app.post("/api/samples")
    def samples_add(reset: bool = False):
        desk.reset() if reset else desk.load_samples()
        return desk.people()

    @app.delete("/api/samples")
    def samples_remove():
        desk.remove_samples()
        return desk.people()

    # -- the person with a problem ---------------------------------------------------------
    @app.post("/api/consult")
    def api_consult(body: ConsultIn):
        if not body.ticket and not body.text.strip():
            raise AIError("bad_input")
        return ndjson(consult(core, desk, body.text.strip(), body.asker, body.lang, body.ticket, body.calm, body.confirmed))

    @app.post("/api/tickets/{ticket_id}/calm")
    def calm(ticket_id: int):
        """The person says that it is no emergency. Written into the history, so the staff can see it."""
        desk.set_calm(ticket_id, desk.ticket(ticket_id)["asker"])
        return desk.ticket(ticket_id)

    @app.post("/api/tickets/{ticket_id}/called")
    def called(ticket_id: int):
        desk.note(ticket_id, desk.ticket(ticket_id)["asker"], "called")
        return desk.ticket(ticket_id)

    @app.post("/api/tickets/{ticket_id}/solved")
    def solved(ticket_id: int, body: SolvedIn):
        """Only what a person confirms as solved is counted."""
        t = desk.ticket(ticket_id)
        done = desk.update(ticket_id, t["asker"], status="self" if body.solved else "asked")
        if body.solved:
            core.store.add_saving(APP, "selfsolve", minutes("selfsolve"), f"ticket-{ticket_id}")
        else:
            core.store.remove_saving(APP, "selfsolve", f"ticket-{ticket_id}")
        return {**done, "minutes": minutes("selfsolve")}

    @app.post("/api/tickets/{ticket_id}/send")
    def send(ticket_id: int, body: SendIn):
        t = desk.ticket(ticket_id)
        if t["manual_id"]:
            desk.note(ticket_id, t["asker"], "not_solved", t["manual_title"] or "")
        core.store.remove_saving(APP, "selfsolve", f"ticket-{ticket_id}")
        return desk.update(ticket_id, t["asker"], status="new", note=body.note.strip(), tried_id=t["manual_id"] or t["tried_id"], manual_id=None)

    # -- the staff -----------------------------------------------------------------------------
    @app.get("/api/tickets")
    def tickets(view: str = "open", q: str = "", asker: int | None = None):
        return desk.tickets(view, q, asker)

    @app.get("/api/tickets.csv")
    def tickets_csv(lang: str = "en"):
        return Response(desk.csv(i18n.bundle(lang, LOCALES)["csv.head"].split("|")), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="tickets.csv"'})

    @app.get("/api/tickets/{ticket_id}")
    def ticket(ticket_id: int):
        t = desk.ticket(ticket_id)
        question = f"{t['text']}\n{t['note']}"
        return {**t, "similar": [] if t["urgent"] else desk.similar(question, ticket_id), "near": [] if t["urgent"] else [h for h in desk.search(t["text"], 2) if h["coverage"] >= NEAR],
                "card": desk.cards()[t["urgent"]] if t["urgent"] else None}

    @app.put("/api/tickets/{ticket_id}")
    def ticket_update(ticket_id: int, body: TicketIn):
        changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if k in ("status", "staff", "category", "urgent", "answer") and v is not None}
        done = desk.update(ticket_id, body.who, body.version, **changes)
        if body.from_draft and changes.get("status") == "answered":
            core.store.add_saving(APP, "reply", minutes("reply"), f"ticket-{ticket_id}")
        return done

    @app.delete("/api/tickets/{ticket_id}")
    def ticket_delete(ticket_id: int):
        desk.delete(ticket_id)
        return {"ok": True}

    @app.post("/api/tickets/{ticket_id}/reply")
    def ticket_reply(ticket_id: int, body: DraftIn):
        desk.ticket(ticket_id)
        return ndjson(reply(core, desk, ticket_id, body.confirmed))

    # -- manuals ---------------------------------------------------------------------------------
    @app.get("/api/manuals")
    def manuals():
        return desk.manuals()

    @app.get("/api/manuals.zip")
    def manuals_zip():
        """Everything as Markdown files, so nobody is locked in."""
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
            for m in desk.manuals():
                if m["state"] == "public":
                    full = desk.manual(m["id"])
                    z.writestr(re.sub(r'[\\/:*?"<>|\x00-\x1f]', "_", f"{m['id']:03d}_{m['title']}")[:90] + ".md", f"# {full['title']}\n{full['body']}\n")
        return Response(buffer.getvalue(), media_type="application/zip", headers={"Content-Disposition": 'attachment; filename="manuals.zip"'})

    @app.post("/api/manuals")
    def manual_add(body: ManualIn):
        return desk.add_manual(body.title, body.body)

    @app.post("/api/manuals/file")
    async def manual_file(file: UploadFile = File(...)):
        raw = await file.read(MAX_BYTES + 1)
        name = Path((file.filename or "document").replace("\\", "/")).name
        text = await asyncio.to_thread(read_file, name, raw)
        title, body = parse_manual(text) if text.startswith("# ") else (Path(name).stem, text)
        return await asyncio.to_thread(desk.add_manual, title, body)

    @app.post("/api/manuals/draft")
    def manual_draft(body: MakeIn):
        return drafts.make(core, desk, body.tickets)

    @app.get("/api/manuals/{manual_id}")
    def manual(manual_id: int):
        return desk.manual(manual_id)

    @app.put("/api/manuals/{manual_id}")
    def manual_save(manual_id: int, body: ManualIn):
        return desk.save_manual(manual_id, body.version, body.title, body.body, level=body.level)

    @app.post("/api/manuals/{manual_id}/publish")
    def manual_publish(manual_id: int, body: ManualIn):
        done = desk.publish(manual_id, body.version, body.title, body.body, body.merge_into)
        core.store.add_saving(APP, "manual_draft", minutes("manual_draft"), f"manual-{manual_id}")
        return {**done, "minutes": minutes("manual_draft")}

    @app.post("/api/manuals/{manual_id}/restore/{revision_id}")
    def manual_restore(manual_id: int, revision_id: int):
        return desk.restore(manual_id, revision_id)

    @app.delete("/api/manuals/{manual_id}")
    def manual_delete(manual_id: int):
        desk.delete_manual(manual_id)
        return {"ok": True}

    # -- overview and emergency cards ------------------------------------------------------------------
    @app.get("/api/insight")
    def api_insight():
        return insight.report(desk, minutes("selfsolve"))

    @app.get("/api/cards")
    def cards():
        return desk.cards()

    @app.put("/api/cards/{kind}")
    def card_save(kind: str, body: CardIn):
        return desk.save_card(kind, body.model_dump(exclude_unset=True))

    app.mount("/mcp", mcp_http)
    webapp.dress(app, core, HERE, LOCALES)
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8766")))
    return app
