"""ShiruBase web application.

Every address below takes the person who is looking (``me``). What a department may not see is answered exactly like
something that does not exist.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
import uuid
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from ai_core import webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.files import MAX_BYTES
from ai_core.server import STATUS

from . import APP, __version__, conflicts, mcp_app, revisions, samples_file
from .ask import Ask
from .checks import Checks
from .library import Library
from .search import Search

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
# minutes saved: looking for the right clause / finding and settling a contradiction / checking what a revision touches
DEFAULT_MINUTES = {"rule_found": 8, "settled": 30, "revision": 40}
STATUS.update(doc_missing=404, person_missing=404, finding_missing=404, folder_missing=404, check_busy=409, check_no_model=503, not_keeper=403)
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=500)
    me: int
    day: str = ""
    lang: str = "en"
    confirmed: bool = False


class UsefulIn(BaseModel):
    id: str = Field(min_length=8, max_length=64)
    useful: bool = True


class DocIn(BaseModel):
    title: str | None = None
    number: str | None = None
    owner: str | None = None
    version: str | None = None
    effective: str | None = None
    expires: str | None = None
    review: str | None = None
    level: str | None = None
    withdrawn: bool | None = None
    scope: list[str] | None = None
    everybody: bool | None = None


class StateIn(BaseModel):
    state: str
    note: str = Field(default="", max_length=500)


class PersonIn(BaseModel):
    name: str = Field(max_length=60)
    dept: str = Field(max_length=40)
    keeper: bool = False


class FolderIn(BaseModel):
    path: str = Field(min_length=1, max_length=1000)


def create_app(autostart: bool = True) -> FastAPI:
    core = Core(APP)
    library = Library()
    search = Search(core, library)
    checks = Checks(core, library, search)
    ask = Ask(core, library, search, checks)
    mcp = mcp_app.create(library, search)
    mcp_http = mcp.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)

    @asynccontextmanager
    async def lifespan(_app):
        async with mcp.session_manager.run():
            if autostart:
                await asyncio.to_thread(core.autostart)
                search.prepare()
            yield
        checks.stop()
        core.close()

    app = FastAPI(title="ShiruBase", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.library, app.state.search, app.state.checks = core, library, search, checks

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    def dept(me: int) -> str:
        return library.person(me)["dept"]

    def keeper(me: int) -> dict:
        person = library.person(me)
        if not person["keeper"]:
            raise AIError("not_keeper")
        return person

    def mine(me: int, doc_id: int) -> dict:
        """The document, when this person looks after documents and may see this one."""
        return library.seen_by(doc_id, keeper(me)["dept"])

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(library.path.parent), "max_mb": MAX_BYTES // 1024 ** 2,
                "today": library.today().isoformat(), "samples": any(d["sample"] for d in library.all()), "people": library.people(), "depts": library.depts()}

    # -- asking ------------------------------------------------------------------------------------
    @app.post("/api/ask")
    def api_ask(body: AskIn):
        if body.day and not re.fullmatch(r"\d{4}-\d\d-\d\d", body.day):
            raise AIError("bad_input")
        who, ref = dept(body.me), uuid.uuid4().hex

        def events():
            yield json.dumps({"type": "start", "id": ref}) + "\n"
            try:
                for event in ask.stream(body.question.strip(), who, body.day, body.lang, body.confirmed):
                    yield json.dumps(event, ensure_ascii=False) + "\n"
            except AIError as exc:
                yield json.dumps({"type": "error", **exc.as_dict()}, ensure_ascii=False) + "\n"
        return StreamingResponse(events(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    @app.post("/api/useful")
    def useful(body: UsefulIn):
        if body.useful:
            core.store.add_saving(APP, "rule_found", minutes("rule_found"), body.id)
        else:
            core.store.remove_saving(APP, "rule_found", body.id)
        return {"useful": body.useful, "minutes": minutes("rule_found")}

    @app.get("/api/search/status")
    def search_status():
        return {**search.progress, "ready": core.embedder.available(), "busy": search.busy()}

    @app.post("/api/search/prepare")
    def search_prepare():
        search.prepare()
        return search_status()

    # -- documents ------------------------------------------------------------------------------------
    @app.get("/api/docs")
    def docs(me: int):
        """Newest version first inside a document; documents by number."""
        seen, states = library.visible(dept(me)), library.states(library.all())
        order = {"current": 0, "coming": 1, "expired": 2, "old": 3, "withdrawn": 4}
        return sorted(({**d, "state": states[d["id"]]} for d in seen), key=lambda d: (d["number"] or "\uffff", d["title"], order[states[d["id"]]], d["effective"]))

    @app.get("/api/docs/{doc_id}")
    def doc_one(doc_id: int, me: int):
        d = library.seen_by(doc_id, dept(me))
        states = library.states(library.all())
        family = [{k: x[k] for k in ("id", "title", "version", "effective", "expires")} | {"state": states[x["id"]]} for x in library.visible(dept(me)) if x["family"] == d["family"]]
        return {**d, "state": states[doc_id], "clauses": search.rows([d]), "versions": sorted(family, key=lambda x: x["effective"], reverse=True)}

    @app.get("/api/docs/{doc_id}/changes")
    def doc_changes(doc_id: int, me: int, before: int = 0):
        """This version against the one before it, and what else has to be looked at."""
        who = dept(me)
        d, seen = library.seen_by(doc_id, who), library.visible(who)
        older = [x for x in seen if x["family"] == d["family"] and x["id"] != doc_id and not x["withdrawn"] and x["effective"] < d["effective"]]
        old = library.seen_by(before, who) if before else max(older, key=lambda x: x["effective"], default=None)
        if old is None:
            return {"old": None, "changes": [], "impact": []}
        changes = revisions.compare(search.rows([old]), search.rows([d]))
        others = [r for r in search.rows(library.in_force(who)) if r["family"] != d["family"]]
        return {"old": {k: old[k] for k in ("id", "title", "version", "effective")}, "changes": changes, "impact": revisions.impact(changes, d["title"], others, near), "minutes": minutes("revision")}

    def near(row: dict, rows: list[dict]) -> list[tuple[float, dict]]:
        if not rows:
            return []
        from ai_core.embed import similarity
        from ai_core.textindex import TextIndex
        if core.embedder.available():
            try:
                v = search.vectors([row, *rows])
                return [(s, r) for r in rows if (s := similarity(v[row["sha"]], v[r["sha"]])) >= conflicts.rules_for(row["text"]).LEAST]
            except AIError:
                pass
        hits = TextIndex([r["text"] for r in rows], [r["topic"] for r in rows]).search(f"{row['topic']} {row['text']}", 5)
        return [(h["coverage"], rows[h["index"]]) for h in hits if h["coverage"] >= .35]

    @app.post("/api/docs/{doc_id}/reviewed")
    def doc_reviewed(doc_id: int, me: int):
        mine(me, doc_id)
        core.store.add_saving(APP, "revision", minutes("revision"), f"revision-{doc_id}")
        return {"minutes": minutes("revision")}

    @app.post("/api/docs")
    async def doc_add(me: int, file: UploadFile = File(...)):
        who = keeper(me)["dept"]
        raw = await file.read(MAX_BYTES + 1)
        done = await asyncio.to_thread(library.add, file.filename or "document", raw, who)
        search.prepare()
        return done

    @app.post("/api/practice")
    def practice(me: int):
        name, raw = samples_file.word_file(date.today())
        done = library.add(name, raw, keeper(me)["dept"])
        search.prepare()
        return done

    @app.get("/api/practice.docx")
    def practice_file():
        return Response(samples_file.word_file(date.today())[1], media_type=WORD, headers={"Content-Disposition": 'attachment; filename="practice.docx"'})

    @app.put("/api/docs/{doc_id}")
    def doc_change(doc_id: int, body: DocIn, me: int):
        mine(me, doc_id)
        changes = {k: v for k, v in body.model_dump(exclude_unset=True).items() if k not in ("everybody", "scope") and v is not None}
        if body.everybody:
            changes["scope"] = None
        elif body.scope is not None:
            changes["scope"] = body.scope
        done = library.update(doc_id, changes)
        search.prepare()
        return done

    @app.delete("/api/docs/{doc_id}")
    def doc_delete(doc_id: int, me: int):
        mine(me, doc_id)
        library.delete(doc_id)
        return {"ok": True}

    # -- folders ------------------------------------------------------------------------------------------
    @app.get("/api/folders")
    def folders(me: int):
        keeper(me)
        return library.folders()

    @app.post("/api/folders")
    def folder_add(body: FolderIn, me: int):
        done = library.add_folder(body.path, keeper(me)["dept"])
        search.prepare()
        return done

    @app.post("/api/folders/{folder_id}/sync")
    def folder_sync(folder_id: int, me: int):
        done = library.sync(folder_id, keeper(me)["dept"])
        search.prepare()
        return done

    @app.delete("/api/folders/{folder_id}")
    def folder_remove(folder_id: int, me: int):
        keeper(me)
        library.remove_folder(folder_id)
        return {"ok": True}

    # -- findings --------------------------------------------------------------------------------------------
    @app.get("/api/checks")
    def check_list(me: int):
        progress = dict(checks.progress)        # before the list: otherwise "done" could stand next to a list from before the end
        return {**checks.findings(dept(me)), "progress": progress, "missed": library.missed() if library.person(me)["keeper"] else [], "minutes": minutes("settled")}

    @app.get("/api/checks/progress")
    def check_progress():
        return checks.progress

    @app.post("/api/checks/start")
    def check_start(me: int, lang: str = "en"):
        keeper(me)
        checks.start(lang)
        return checks.progress

    @app.post("/api/checks/stop")
    def check_stop(me: int):
        keeper(me)
        checks.stop()
        return checks.progress

    @app.put("/api/checks/{key}")
    def check_state(key: str, body: StateIn, me: int):
        person = keeper(me)
        done = checks.set_state(key, body.state, body.note, person["name"], person["dept"])
        if done["kind"] in ("conflict", "suspect", "reference"):
            if body.state == "fixed":
                core.store.add_saving(APP, "settled", minutes("settled"), f"finding-{key}")
            else:
                core.store.remove_saving(APP, "settled", f"finding-{key}")
        return done

    # -- people and samples ------------------------------------------------------------------------------------
    @app.post("/api/people")
    def person_add(body: PersonIn):
        return library.add_person(body.name, body.dept, body.keeper)

    @app.delete("/api/people/{person_id}")
    def person_remove(person_id: int):
        return library.remove_person(person_id)

    @app.post("/api/samples")
    def samples_again(reset: bool = False):
        checks.stop()
        checks.wait(30)
        library.reset() if reset else library.load_samples()
        search.prepare()
        return {"ok": True}

    @app.delete("/api/samples")
    def samples_remove():
        library.remove_samples()
        return {"ok": True}

    app.mount("/mcp", mcp_http)
    webapp.dress(app, core, HERE, LOCALES)
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8767")))
    return app
