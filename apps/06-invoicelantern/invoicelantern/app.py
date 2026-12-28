"""The web application."""
from __future__ import annotations

import asyncio
import json
import os
import uuid
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from ai_core import i18n, webapp
from ai_core.core import Core
from ai_core.download import Download
from ai_core.errors import AIError
from ai_core.files import MAX_BYTES
from ai_core.server import STATUS

from . import APP, NAME, __version__, countries, export, mcp_app, models
from .ai import ACCOUNTS, Ask, letter
from .tray import KINDS, Tray, read_value

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
# minutes that typing takes (assumed): the head of one paper, and one line of items. The time that is really spent here is measured and taken off.
DEFAULT_MINUTES = {"paper_typed": 3, "line_typed": 0.4}
STATUS.update(paper_missing=404, paper_not_read=409, paper_done=409, still_open=409, bank_open=409, reader_missing=409, no_papers=409)
SHEET = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ChangeIn(BaseModel):
    values: dict[str, dict] = Field(default_factory=dict)
    right: list[str] = Field(default_factory=list, max_length=200)
    account: str | None = Field(default=None, max_length=40)
    seconds: float = Field(default=0, ge=0, le=86400)


class SecondsIn(BaseModel):
    seconds: float = Field(default=0, ge=0, le=86400)


class OwnIn(BaseModel):
    names: list[str] = Field(max_length=10)
    home: str = Field(default="", max_length=2)


class TextIn(BaseModel):
    kind: str = Field(max_length=20)
    text: str = Field(max_length=300)
    paper: int | None = None


class AskIn(BaseModel):
    confirmed: bool = False
    draft: str = Field(default="", max_length=4000)


def attachment(name: str) -> dict:
    return {"Content-Disposition": f"attachment; filename=\"download\"; filename*=UTF-8''{quote(name)}"}


def create_app(autostart: bool = True, reader=None) -> FastAPI:
    core = Core(APP)
    tray = Tray(reader=reader)
    ask = Ask(core, tray)
    mcp = mcp_app.create(tray)
    mcp_http = mcp.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)
    fetch: dict[str, Download] = {}

    @asynccontextmanager
    async def lifespan(_app):
        async with mcp.session_manager.run():
            tray.start()
            if autostart:
                await asyncio.to_thread(core.autostart)
            yield
        for d in fetch.values():
            d.pause()
        await asyncio.to_thread(tray.close)
        core.close()

    app = FastAPI(title=NAME, version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.tray, app.state.ask = core, tray, ask

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    def typed(p: dict) -> float:
        """Minutes that typing this paper would take."""
        return minutes("paper_typed") + minutes("line_typed") * p.get("items", 0)

    def summary(r: dict) -> dict:
        p = tray.summary(r)
        return p | {"typed": round(typed(p), 1)} if p.get("type") else p

    async def body_of(file: UploadFile) -> bytes:
        raw = await file.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise AIError("doc_too_big", mb=MAX_BYTES // 1024 ** 2)
        return raw

    def reading() -> dict:
        d = fetch.get("reading")
        return {"ready": models.ready(), "mb": round(sum(f["size"] for f in models.FILES) / 1e6), "download": d.status() if d else None}

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(tray.folder), "max_mb": MAX_BYTES // 1024 ** 2, "kinds": KINDS, "accounts": ACCOUNTS, "countries": {k: {"currency": c.currency, "look": c.look} for k, c in countries.COUNTRIES.items()}, "currencies": countries.CURRENCIES, "reading": reading()}

    # -- the parts that read letters -----------------------------------------------------------------
    @app.get("/api/reading")
    def reading_state():
        return reading()

    @app.post("/api/reading")
    def reading_get():
        if not models.ready() and (not fetch.get("reading") or fetch["reading"].state not in ("running", "verifying")):
            fetch["reading"] = Download("reading", models.items())
            fetch["reading"].start()
        return reading()

    # -- papers --------------------------------------------------------------------------------------------
    @app.get("/api/papers")
    def papers():
        return {"papers": [summary(r) for r in reversed(tray._rows())], "progress": tray.progress, "own": tray.own(), "home": tray.home()}

    @app.post("/api/papers")
    async def papers_add(file: UploadFile = File(...)):
        raw = await body_of(file)
        return {"id": await asyncio.to_thread(tray.add, file.filename or "paper.pdf", raw)}

    @app.get("/api/papers/{pid}")
    def paper(pid: int):
        r = tray.row(pid)
        rec = tray.record(r)
        out = summary(r) | {"record": rec, "letter": None}
        if rec:
            out |= {"todo": tray.looks(rec), "letter": letter(rec, (tray.own() or [""])[0])}
        return out

    @app.put("/api/papers/{pid}")
    def paper_change(pid: int, body: ChangeIn):
        tray.change(pid, body.values, body.right, body.account, body.seconds)
        return paper(pid)

    @app.delete("/api/papers/{pid}")
    def paper_delete(pid: int):
        tray.row(pid)
        tray.delete(pid)
        core.store.remove_saving(APP, "paper_done", f"paper-{pid}")
        return {"ok": True}

    def finish(pid: int, seconds: float) -> dict:
        r = tray.finish(pid, seconds)
        p = tray.summary(r)
        saved = max(0., typed(p) - r["seconds"] / 60)
        core.store.remove_saving(APP, "paper_done", f"paper-{pid}")
        core.store.add_saving(APP, "paper_done", round(saved, 2), f"paper-{pid}")
        return summary(r)

    @app.post("/api/papers/{pid}/done")
    def paper_done(pid: int, body: SecondsIn):
        return finish(pid, body.seconds)

    @app.delete("/api/papers/{pid}/done")
    def paper_reopen(pid: int):
        core.store.remove_saving(APP, "paper_done", f"paper-{pid}")
        return summary(tray.reopen(pid))

    @app.post("/api/done")
    def all_done(body: SecondsIn):
        """Finishes every paper on which nothing is open and nothing was found wrong. The others are finished one by one."""
        ready = [p["id"] for p in tray.all() if p["state"] == "read" and not p["done"] and not p["looks"] and not p["findings"]]
        for pid in ready:
            finish(pid, body.seconds / max(1, len(ready)))
        return {"done": ready}

    @app.post("/api/papers/{pid}/again")
    def paper_again(pid: int):
        if tray.row(pid)["done"]:
            raise AIError("paper_done")
        tray._set(pid, state="waiting", edits="{}")
        tray._wake.set()
        return {"ok": True}

    @app.get("/api/papers/{pid}/page/{n}.jpg")
    def paper_page(pid: int, n: int):
        return FileResponse(tray.picture(pid, n), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=60"})

    @app.get("/api/papers/{pid}/crop/{n}")
    def paper_crop(pid: int, n: int, x0: float, y0: float, x1: float, y1: float, around: float = 1.):
        return Response(tray.crop(pid, n, [x0, y0, x1, y1], min(max(around, .2), 6.)), media_type="image/jpeg", headers={"Cache-Control": "private, max-age=60"})

    @app.get("/api/papers/{pid}/file")
    def paper_file(pid: int):
        r = tray.row(pid)
        return FileResponse(tray.source(pid), media_type="application/octet-stream", headers=attachment(r["name"]))

    @app.get("/api/todo")
    def todo():
        """Every place that needs a person, over all papers."""
        out = []
        for r in tray._rows("state='read' AND done=''"):
            rec = tray.record(r)
            out += [{"paper": r["id"], "name": r["name"], "type": rec["type"]["value"], "issuer": (rec["fields"].get("issuer") or {}).get("value"), "pages": rec["pages"], **x} for x in tray.looks(rec)]
        return out

    @app.post("/api/read_value")
    def value_of(body: TextIn):
        rec = tray.record(tray.row(body.paper)) if body.paper else None
        got = read_value(body.kind, body.text, *((rec["order"], rec["mark"]) if rec else ()))
        return {"value": None, "options": got} if isinstance(got, list) else {"value": got, "options": []}

    # -- vendors, the own company --------------------------------------------------------------------------
    @app.get("/api/vendors")
    def vendors():
        return [{k: v[k] for k in ("vkey", "name", "reg_no", "account", "papers")} | {"shown": sorted(v["hints"]), "banks": [{"tail": b["key"][-4:], "date": b["date"], "said": b["said"]} for b in v["banks"]]} for v in tray.vendors()]

    @app.delete("/api/vendors/{vkey}")
    def vendor_forget(vkey: str):
        tray.forget(vkey)
        return {"ok": True}

    @app.put("/api/own")
    def own(body: OwnIn):
        if body.home and body.home not in countries.COUNTRIES:
            raise AIError("bad_input", field="home")
        tray.meta("own", "\n".join(x.strip()[:80] for x in body.names if x.strip()))
        tray.meta("home", body.home)
        return {"own": tray.own(), "home": tray.home()}

    # -- AI ----------------------------------------------------------------------------------------------------
    def events(source):
        def lines():
            yield json.dumps({"type": "start", "id": uuid.uuid4().hex}) + "\n"
            try:
                yield json.dumps({"type": "result", **source()}, ensure_ascii=False) + "\n"
            except AIError as exc:
                yield json.dumps({"type": "error", **exc.as_dict()}, ensure_ascii=False) + "\n"
        return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    @app.post("/api/papers/{pid}/find")
    def paper_find(pid: int, body: AskIn):
        tray.row(pid)
        return events(lambda: ask.find(pid, body.confirmed))

    @app.post("/api/papers/{pid}/account")
    def paper_account(pid: int, body: AskIn):
        tray.row(pid)
        return events(lambda: ask.account(pid, body.confirmed))

    @app.post("/api/papers/{pid}/mail")
    def paper_mail(pid: int, body: AskIn):
        tray.row(pid)
        return events(lambda: ask.mail(pid, body.draft, body.confirmed))

    # -- handing on ----------------------------------------------------------------------------------------------
    def chosen(month: str, state: str) -> list[dict]:
        rows = [r for r in tray._rows("state='read'") if (not month or r["day"][:7] == month) and (state != "done" or r["done"])]
        if not rows:
            raise AIError("no_papers")
        return rows

    def words(lang: str) -> export.Say:
        texts = i18n.bundle(lang, LOCALES)
        return lambda key: texts.get(key, key)

    def named(what: str, month: str, ending: str) -> dict:
        return attachment(f"{NAME}_{what}_{month or date.today().isoformat()}{ending}")

    @app.get("/api/export.xlsx")
    def export_excel(month: str = "", state: str = "done", lang: str = "en"):
        say = words(lang)
        return Response(export.to_excel(tray, chosen(month, state), say), media_type=SHEET, headers=named(say("out.sheet_papers"), month, ".xlsx"))

    @app.get("/api/export.csv")
    def export_csv(month: str = "", state: str = "done", lang: str = "en"):
        say = words(lang)
        return Response(export.to_csv(*export.heads(tray, chosen(month, state), say)), media_type="text/csv; charset=utf-8", headers=named(say("out.sheet_papers"), month, ".csv"))

    @app.get("/api/export_lines.csv")
    def export_lines(month: str = "", state: str = "done", lang: str = "en"):
        say = words(lang)
        return Response(export.to_csv(*export.lines(tray, chosen(month, state), say)), media_type="text/csv; charset=utf-8", headers=named(say("out.sheet_lines"), month, ".csv"))

    @app.get("/api/export/{program}.csv")
    def export_program(program: str, month: str = "", state: str = "done"):
        if program not in export.PROGRAMS:
            raise AIError("bad_input", field="program")
        names, rows = export.PROGRAMS[program](tray, chosen(month, state))
        if not rows:
            raise AIError("no_papers")
        return Response(export.to_csv(names, rows, "%d/%m/%Y"), media_type="text/csv; charset=utf-8", headers=named(program, month, ".csv"))

    @app.get("/api/store.zip")
    def export_store(month: str = "", state: str = "done", lang: str = "en"):
        say = words(lang)
        return Response(export.store(tray, chosen(month, state), say), media_type="application/zip", headers=named(say("out.archive_name"), month, ".zip"))

    # -- samples -----------------------------------------------------------------------------------------------------
    @app.post("/api/samples")
    def samples_again():
        tray.load_samples()
        return {"ok": True}

    @app.delete("/api/samples")
    def samples_remove():
        for p in tray.all():
            if p["sample"]:
                core.store.remove_saving(APP, "paper_done", f"paper-{p['id']}")
        tray.remove_samples()
        return {"ok": True}

    app.mount("/mcp", mcp_http)
    webapp.dress(app, core, HERE, LOCALES)
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8770")))
    return app
