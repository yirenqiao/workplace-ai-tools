"""StrataDB web application."""
from __future__ import annotations

import asyncio
import csv
import io
import json
import os
import threading
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal

from fastapi import FastAPI, Header
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from ai_core import catalog, i18n, webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.paths import data_dir
from ai_core.server import STATUS

from . import APP, __version__, ask, costs, mcp_app, samples
from .library import PEOPLE, READERS, Library
from .memory import APPS, Memory
from .store import StoreError

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
DEFAULT_MINUTES = {"answer_reused": 0.5}          # assumed: waiting for the AI and coming back to the work. Counts only when a person says that the answer helped.
STATUS.update(entry_missing=404, doc_missing=404, app_unknown=404, memory_key=403, memory_locked=423)


class AskIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    lang: str = Field(default="en", max_length=5)
    person: str = Field(default="staff", max_length=10)
    mode: Literal["", "again", "new"] = ""
    replaces: str = Field(default="", max_length=40)
    log: str = Field(default="", max_length=40)
    confirmed: bool = False


class SameIn(BaseModel):
    question: str = Field(min_length=1, max_length=1000)
    lang: str = Field(default="en", max_length=5)
    person: str = Field(default="staff", max_length=10)
    log: str = Field(default="", max_length=40)


class DocIn(BaseModel):
    title: str = Field(min_length=1, max_length=120)
    text: str = Field(min_length=1, max_length=200_000)
    readers: Literal["all", "hr"] = "all"


class AppIn(BaseModel):
    on: bool = False
    share: bool = False
    confidential: bool = False


class PriceIn(BaseModel):
    days: int | None = Field(default=None, ge=0, le=3650)
    rate: float | None = Field(default=None, gt=0, le=10000)
    model: str = Field(default="", max_length=100)
    price_in: float | None = Field(default=None, ge=0, le=10000)
    price_out: float | None = Field(default=None, ge=0, le=10000)


class Passage(BaseModel):
    id: str = Field(max_length=64, pattern=r"^[0-9a-f]{8,64}$")
    level: Literal["public", "internal", "confidential"] = "internal"


class LookupIn(BaseModel):
    question: str = Field(min_length=1, max_length=4000)
    lang: str = Field(default="en", max_length=5)
    context: str = Field(min_length=8, max_length=64, pattern=r"^[0-9a-f]+$")
    passages: list[Passage] = Field(max_length=100)
    level: Literal["public", "internal", "confidential"] = "public"


class RememberIn(LookupIn):
    text: str = Field(min_length=1, max_length=40_000)
    cited: list[int] = Field(max_length=100)
    model: str = Field(default="", max_length=100)
    place: Literal["local", "external"] = "local"
    tokens_in: int = Field(default=0, ge=0, le=10_000_000)
    tokens_out: int = Field(default=0, ge=0, le=10_000_000)
    prompt: int = Field(default=0, ge=0, le=10_000_000)          # rough count, used when the API reported none
    seconds: float = Field(default=0, ge=0, le=86400)


def create_app(autostart: bool = True, engine: str = "") -> FastAPI:
    core = Core(APP)
    shape = lambda: catalog.get(core.settings["search_model"])["pair"]          # noqa: E731

    def embed(text: str):
        if not core.embedder.available():
            return None
        try:
            return core.embedder._vectors([shape().replace("{text}", text[:1800])])[0]
        except AIError:          # then only the very same question is recognised
            return None

    folder = data_dir() / "stratadb"
    try:
        memory = Memory(folder, embed, engine=engine or os.environ.get("STRATADB_ENGINE", ""), fiscal=core.settings["fiscal_start"], currency=lambda: core.settings["currency"])
    except StoreError as exc:
        raise SystemExit(f"StrataDB: {exc.detail or exc.code}\n{folder}") from exc
    library = Library(memory, core)
    url = f"http://127.0.0.1:{os.environ.get('GENBA_PORT', '8777')}"
    address = data_dir() / "memory.json"
    if memory._meta("started") is None:
        samples.load(memory, library)
        memory._put([("m:started", True)])
    mcp = mcp_app.create(memory)
    mcp_http = mcp.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)

    def prepare() -> None:
        try:
            memory.add_missing_vectors()
        except (StoreError, AIError):
            pass

    @asynccontextmanager
    async def lifespan(_app):
        async with mcp.session_manager.run():
            memory.announce(address, url)
            if autostart:
                await asyncio.to_thread(core.autostart)
                threading.Thread(target=prepare, daemon=True).start()
            yield
        address.unlink(missing_ok=True)          # the other apps then ask the AI, as without StrataDB
        core.close()
        await asyncio.to_thread(memory.close)

    app = FastAPI(title="StrataDB", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.memory, app.state.library = core, memory, library

    @app.exception_handler(StoreError)
    async def _store_error(_request, exc: StoreError):
        return Response(json.dumps({"error": {"code": "store", "params": {"detail": exc.code}}}), 500, media_type="application/json")

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(folder), "people": list(PEOPLE), "readers": list(READERS), "sources": costs.TABLE["sources"]}

    # -- money and overview ----------------------------------------------------------------------------------------------
    @app.get("/api/overview")
    def overview():
        held = [r for r in memory.log(200, ("none", "near")) if r["how"] or r["kind"] == "near"]
        return {"saved": memory.saved(), "memory": memory.summary(), "held": held[:30], "search": core.embedder.available(), "sample": any(e["sample"] for e in memory.entries())}

    @app.get("/api/saved.csv")
    def saved_csv(lang: str = "en"):
        s, out, texts = memory.saved(), io.StringIO(), i18n.bundle(lang, LOCALES)
        w = csv.writer(out)
        w.writerow([texts[f"csv.{k}"].replace("{currency}", s["currency"]) for k in ("app", "model", "count", "in", "out", "price_in", "price_out", "rate", "saved")])
        for r in s["rows"]:
            w.writerow([r["app"], ("'" if r["model"][:1] in "=+-@" else "") + r["model"], r["count"], r["in"], r["out"], r["price"]["in"], r["price"]["out"], s["rate"], r["amount"]])
        return Response("\ufeff" + out.getvalue(), media_type="text/csv; charset=utf-8", headers={"Content-Disposition": 'attachment; filename="stratadb_saved.csv"'})

    @app.get("/api/prices")
    def prices():
        s = memory.settings()
        return {"table": costs.TABLE, "own": s["prices"], "rate": memory.rate(), "currency": memory.currency(), "days": s["days"], "unknown": memory.saved()["unknown"]}

    @app.put("/api/prices")
    def prices_put(body: PriceIn):
        changes: dict = {"days": body.days} if body.days is not None else {}
        if body.rate is not None:
            changes["rates"] = memory.settings()["rates"] | {memory.currency(): body.rate}
        if body.model.strip():
            own = dict(memory.settings()["prices"])
            if body.price_in is None or body.price_out is None:
                own.pop(body.model.strip(), None)
            else:
                own[body.model.strip()] = {"in": body.price_in, "out": body.price_out}
            changes["prices"] = own
        memory.settings(changes)
        return prices()

    @app.get("/api/tries")
    def tries(lang: str = "en"):
        return samples.tries(memory, library, lang)

    # -- asking ------------------------------------------------------------------------------------------------------------
    @app.post("/api/ask")
    def ask_(body: AskIn):
        def lines():
            yield json.dumps({"type": "start", "id": uuid.uuid4().hex}) + "\n"
            try:
                for e in ask.stream(core, memory, library, body.question.strip(), body.lang, body.person, body.mode, body.replaces, body.log, body.confirmed):
                    yield json.dumps(e, ensure_ascii=False) + "\n"
            except AIError as exc:
                yield json.dumps({"type": "error", **exc.as_dict()}, ensure_ascii=False) + "\n"
            except StoreError as exc:
                yield json.dumps({"type": "error", "code": "store", "params": {"detail": exc.code}}, ensure_ascii=False) + "\n"
        return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    @app.post("/api/entries/{eid}/same")
    def same(eid: str, body: SameIn):
        rows = library.readable(body.person)
        return ask.card(memory.same(eid, body.question, APP, lang=body.lang, now=rows, shown=library.search(body.question, rows), log=body.log), memory)

    @app.post("/api/useful/{log}")
    def useful(log: str):
        return {"counted": core.store.add_saving(APP, "answer_reused", minutes("answer_reused"), log[:40])}

    # -- what is remembered ----------------------------------------------------------------------------------------------------
    @app.get("/api/entries")
    def entries(person: str = "staff"):
        """A confidential answer is listed only for those who may read every text behind it. The others learn just how many there are."""
        may = {r["id"] for r in library.readable(person)}
        open_ = [e for e in memory.entries() if e["level"] != "confidential" or e["seen"] and all(x["id"] in may for x in e["seen"])]
        used: dict[str, int] = {}
        for r in memory.log(100_000, ("hit",)):
            if "entry" in r:
                used[r["entry"]] = used.get(r["entry"], 0) + 1
        rows = [{k: e.get(k) for k in ("id", "app", "question", "also", "text", "asked_at", "until", "level", "model", "place", "state", "stale_at", "stale_why", "sample", "lang")} | {"used": used.get(e["id"], 0), "sources": [{"doc": s.get("doc", ""), "heading": s.get("heading", "")} for s in e["sources"]]} for e in open_]
        return {"rows": rows, "hidden": memory.summary()["entries"] - len(rows)}

    @app.delete("/api/entries/{eid}")
    def entry_delete(eid: str):
        memory.forget(eid)
        return {"ok": True}

    @app.delete("/api/entries")
    def entries_clear():
        memory.clear()
        return {"ok": True}

    # -- texts -------------------------------------------------------------------------------------------------------------------
    @app.get("/api/docs")
    def docs(person: str = "staff"):
        may = PEOPLE.get(person, PEOPLE["staff"])
        all_ = [e for e in memory.entries() if e["state"] == "ok"]
        rows = [{k: d[k] for k in ("id", "title", "text", "readers", "at", "sample")} | {"answers": sum(any(s.get("doc_id") == d["id"] for s in e["sources"]) for e in all_)} for d in library.docs() if d["readers"] in may]
        return {"rows": rows, "hidden": len(library.docs()) - len(rows)}

    @app.post("/api/docs")
    def doc_add(body: DocIn):
        return library.save(body.title, body.text, body.readers)

    @app.put("/api/docs/{did}")
    def doc_put(did: str, body: DocIn):
        return library.save(body.title, body.text, body.readers, did)

    @app.delete("/api/docs/{did}")
    def doc_delete(did: str):
        return {"outdated": library.remove(did)}

    # -- the other apps ------------------------------------------------------------------------------------------------------------
    @app.get("/api/apps")
    def apps():
        return {"apps": [{"id": a, "name": "StrataDB" if a == APP else APPS[a], **x} for a, x in memory.apps().items()], "file": str(address)}

    @app.put("/api/apps/{name}")
    def app_put(name: str, body: AppIn):
        memory.connect(name, body.on, body.share, body.confidential)
        memory.announce(address, url)
        return apps()

    # Used by ai-core inside the other apps. The app is known by its key; the texts themselves are not sent, only their fingerprints.
    @app.post("/memory/lookup")
    def lookup(body: LookupIn, x_memory_key: str = Header(default="", max_length=100)):
        name, now = memory.app_of(x_memory_key), [p.model_dump() for p in body.passages]
        found = memory.lookup(name, body.question, lang=body.lang, context=body.context, now=now, level=body.level)
        if found["kind"] != "hit":          # not even that something similar exists
            return {"hit": False}
        e = found["entry"]
        return {"hit": True, "id": e["id"], "log": found["log"], "how": found["how"], "text": e["text"], "question": e["question"], "asked_at": e["asked_at"], "model": e["model"], "level": e["level"], "sources": [s["id"] for s in e["sources"]], "cited": e["cited"]}

    @app.post("/memory/remember")
    def remember(body: RememberIn, x_memory_key: str = Header(default="", max_length=100)):
        now = [p.model_dump() for p in body.passages]
        counted = body.tokens_in > 0 and body.tokens_out > 0
        eid = memory.remember(memory.app_of(x_memory_key), body.question, body.text, lang=body.lang, context=body.context, sources=now, seen=now, cited=body.cited, level=body.level, model=body.model, place=body.place,
                              tokens_in=body.tokens_in or body.prompt, tokens_out=body.tokens_out or costs.tokens(body.text), seconds=body.seconds, counted=counted)
        return {"id": eid}

    @app.post("/memory/forget")
    def forget(body: dict, x_memory_key: str = Header(default="", max_length=100)):
        """"Ask again" in another app: the answer is not given again and this use saved nothing."""
        name = memory.app_of(x_memory_key)
        memory.forget(str(body.get("id", ""))[:40], name)
        memory.rejected(str(body.get("log", ""))[:40])
        return {"ok": True}

    # -- care ------------------------------------------------------------------------------------------------------------------------
    @app.post("/api/prepare")
    def prepare_():
        threading.Thread(target=prepare, daemon=True).start()
        return {"ok": True}

    @app.post("/api/verify")
    def verify():
        return memory.store.verify() | {"kind": memory.store.kind}

    @app.post("/api/backup")
    def backup():
        return memory.backup()

    @app.post("/api/samples")
    def samples_again():
        samples.load(memory, library)
        threading.Thread(target=prepare, daemon=True).start()
        return {"ok": True}

    @app.delete("/api/samples")
    def samples_remove():
        samples.remove(memory, library)
        return {"ok": True}

    app.mount("/mcp", mcp_http)
    webapp.dress(app, core, HERE, LOCALES)
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8777")))
    return app
