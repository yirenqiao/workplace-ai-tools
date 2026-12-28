"""FlowForge AI web application."""
from __future__ import annotations

import asyncio
import json
import os
import re
import string
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from ai_core import webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.server import STATUS

from . import APP, __version__, ai, cron, mcp_app, samples, words
from . import flow as flows
from .desk import KEEP_DAYS, Desk
from .space import _is_link

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
# minutes that the same work takes by hand (assumed; can be changed on the savings page, or for a single flow)
DEFAULT_MINUTES = {"flow_run": 15}
STATUS.update(flow_missing=404, run_missing=404, folder_gone=404, run_not_waiting=409, plan_changed=409, not_rehearsed=409, cannot_undo=409, folder_in_use=409, folder_guarded=403, outside=403)


class NewFlowIn(BaseModel):
    flow: dict
    folder: int
    lang: str = Field(default="en", max_length=5)


class FlowIn(BaseModel):
    flow: dict | None = None
    folder: int | None = None
    active: bool | None = None
    minutes: int | None = Field(default=None, ge=0, le=1440)


class DraftIn(BaseModel):
    text: str = Field(max_length=2000)
    folder: int
    lang: str = Field(default="en", max_length=5)
    confirmed: bool = False


class NearIn(BaseModel):
    text: str = Field(default="", max_length=2000)
    lang: str = Field(default="en", max_length=5)


class PathIn(BaseModel):
    path: str = Field(max_length=1000)


class AgreeIn(BaseModel):
    digest: str = Field(max_length=64)


def create_app(autostart: bool = True, desk: Desk | None = None) -> FastAPI:
    core = Core(APP)
    desk = desk or Desk()
    draft = ai.Draft(core)
    mcp = mcp_app.create(desk)
    mcp_http = mcp.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)

    def minutes() -> float:
        return core.settings["minutes"].get("flow_run", DEFAULT_MINUTES["flow_run"])

    def count_saving(run: dict) -> None:
        try:
            own = desk.flow(run["flow_id"])["minutes"]
        except AIError:
            own = None
        core.store.add_saving(APP, "flow_run", minutes() if own is None else own, f"run-{run['id']}")
    desk.on_done = count_saving

    @asynccontextmanager
    async def lifespan(_app):
        async with mcp.session_manager.run():
            desk.start()
            if autostart:
                await asyncio.to_thread(core.autostart)
            yield
        await asyncio.to_thread(desk.close)
        core.close()

    app = FastAPI(title="FlowForge AI", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.desk, app.state.draft = core, desk, draft

    @app.get("/api/info")
    def info():
        spec = {do: {k: {"kind": v[0], "needed": v[2:3] == (True,), "choices": list(v[2]) if v[0] == "choice" else None} for k, v in fields.items()} for do, fields in flows.SPEC.items()}
        return {"version": __version__, "minutes": {"flow_run": minutes()}, "data_dir": str(desk.folder), "keep_days": KEEP_DAYS, "spec": spec, "windows": sys.platform == "win32"}

    # -- flows ----------------------------------------------------------------------------------------------------------
    @app.get("/api/home")
    def home(lang: str = "en"):
        lang = words.known(lang)
        desk.ensure_samples(lang)
        return {"flows": desk.flows(lang), "waiting": desk.runs(lang, 20, ("waiting",)), "recent": desk.runs(lang, 6, ("done", "failed", "error", "undone", "nothing")), "folders": desk.folders(lang), "recovered": desk.recovered}

    @app.post("/api/flows")
    def flow_add(body: NewFlowIn):
        return desk.flow(desk.add_flow(body.flow, body.folder, body.lang))

    @app.get("/api/flows/{fid}")
    def flow_get(fid: int):
        return desk.flow(fid)

    @app.put("/api/flows/{fid}")
    def flow_change(fid: int, body: FlowIn):
        return desk.change_flow(fid, body.flow, body.folder, body.active, body.minutes)

    @app.delete("/api/flows/{fid}")
    def flow_remove(fid: int):
        desk.remove_flow(fid)
        return {"ok": True}

    @app.get("/api/flows/{fid}/file")
    def flow_file(fid: int):
        f = desk.flow(fid)["flow"]
        return Response(json.dumps({"flowforge": 1, **f}, ensure_ascii=False, indent=1), media_type="application/json", headers={"Content-Disposition": f"attachment; filename=\"flow.json\"; filename*=UTF-8''{quote(re.sub(r'[^\w-]+', '_', f['name']) or 'flow')}.json"})

    @app.post("/api/schedule")
    def schedule(body: dict):
        """The form of the screen -> cron, and the next three times."""
        text = cron.build(body)
        out, t = [], desk.now()
        while text and len(out) < 3 and (t := cron.Cron(text).next(t)):
            out.append(t.isoformat())
        return {"cron": text, "next": out}

    @app.post("/api/flows/{fid}/rehearse")
    def flow_rehearse(fid: int):
        return desk.rehearse(fid)

    @app.post("/api/flows/{fid}/preview")
    def flow_preview(fid: int):
        return desk.run(desk.preview(fid))

    # -- runs -----------------------------------------------------------------------------------------------------------
    @app.get("/api/runs")
    def runs(lang: str = "en"):
        return desk.runs(words.known(lang))

    @app.get("/api/runs/{rid}")
    def run(rid: int):
        return desk.run(rid)

    @app.post("/api/runs/{rid}/approve")
    def approve(rid: int, body: AgreeIn):
        return desk.approve(rid, body.digest)

    @app.post("/api/runs/{rid}/undo")
    def undo(rid: int):
        out = desk.undo(rid)
        core.store.remove_saving(APP, "flow_run", f"run-{rid}")
        return out

    @app.post("/api/runs/{rid}/drop")
    def drop(rid: int):
        return desk.drop(rid)

    # -- a flow from words, or from a template --------------------------------------------------------------------------
    @app.get("/api/templates")
    def templates(lang: str = "en"):
        lang = words.known(lang)
        return [{"name": n, "flow": samples.template(n, lang)} for n in samples.TEMPLATES]

    @app.post("/api/near")
    def near(body: NearIn):
        return samples.near(body.text, words.known(body.lang))[:3]

    @app.post("/api/draft")
    def make(body: DraftIn):
        space = desk.space(body.folder)

        def events():
            yield json.dumps({"type": "start", "id": uuid.uuid4().hex}) + "\n"
            try:
                for e in draft.stream(body.text, space, desk.now().date(), words.known(body.lang), body.confirmed):
                    if e["type"] == "result":
                        e["problems"] = flows.problems(e["flow"])
                    yield json.dumps(e, ensure_ascii=False) + "\n"
            except AIError as exc:
                yield json.dumps({"type": "error", **exc.as_dict()}, ensure_ascii=False) + "\n"
        return StreamingResponse(events(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    # -- folders --------------------------------------------------------------------------------------------------------
    @app.get("/api/folders")
    def folders(lang: str = "en"):
        return desk.folders(words.known(lang))

    @app.post("/api/folders")
    def folder_add(body: PathIn):
        return {"id": desk.add_folder(body.path)}

    @app.delete("/api/folders/{fid}")
    def folder_remove(fid: int):
        desk.remove_folder(fid)
        return {"ok": True}

    @app.get("/api/folders/{fid}/look")
    def folder_look(fid: int):
        """For the lists behind the fields: folders and headings that exist, and the files at the top of the list."""
        _, known = ai.look(desk.space(fid))
        return {"folders": known["folders"], "heads": list(dict.fromkeys(h for hs in known["heads"].values() for h in hs))[:80], "files": [{"name": n.name, "size": n.size, "at": n.day.isoformat()} for n in known["files"][:300]], "count": len(known["files"])}

    @app.get("/api/browse")
    def browse(path: str = ""):
        """Names of folders, so that one can be chosen by clicking. No files, no contents."""
        if not path and sys.platform == "win32":
            drives = [f"{c}:\\" for c in string.ascii_uppercase if Path(f"{c}:\\").exists()]
        else:
            drives = []
        try:
            here = (Path(path) if path else Path.home()).resolve()
            inside = sorted((e.name for e in os.scandir(here) if e.is_dir() and not e.name.startswith((".", "$")) and not _is_link(e)), key=str.casefold)[:500]
        except OSError as exc:
            raise AIError("folder_not_there", name=path[:200]) from exc
        return {"path": str(here), "up": str(here.parent) if here.parent != here else "", "folders": [{"name": n, "path": str(here / n)} for n in inside], "drives": drives}

    # -- sample ---------------------------------------------------------------------------------------------------------
    @app.post("/api/samples")
    def samples_again(lang: str = "en"):
        desk.load_samples(words.known(lang))
        return {"ok": True}

    @app.delete("/api/samples")
    def samples_remove(lang: str = "en"):
        desk.remove_samples(words.known(lang))
        return {"ok": True}

    app.mount("/mcp", mcp_http)
    webapp.dress(app, core, HERE, LOCALES)
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8774")))
    return app
