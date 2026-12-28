"""PulseWatch AI web application."""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import time
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from ai_core import webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.server import STATUS

from . import APP, __version__, check, mcp_app, report
from .ai import Ask
from .alert import Alert
from .cause import KINDS
from .desk import LEAST, SAMPLE, Desk
from .shop import SCENES

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
# minutes that the same work takes by hand (assumed; can be changed on the savings page)
DEFAULT_MINUTES = {"find_cause": 30, "report_inner": 60, "report_notice": 20}
STATUS.update(monitor_missing=404, incident_missing=404, change_missing=404, beat_unknown=404, sample_fixed=409, still_stopped=409, name_twice=409, not_approved=409, sample_gone=409)
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
Kind = Literal["inner", "notice"]


class MonitorIn(BaseModel):
    name: str = Field(max_length=80)
    kind: Literal["http", "tcp", "beat"]
    target: str = Field(default="", max_length=500)
    system: str = Field(default="", max_length=80)
    needs: list[int] = Field(default=[], max_length=50)
    every: int = Field(default=60, ge=1, le=86400)
    timeout: int = Field(default=10, ge=1, le=3600)
    slow_ms: int = Field(default=0, ge=0, le=60000)
    keyword: str = Field(default="", max_length=200)
    retries: int = Field(default=1, ge=0, le=10)
    files: list[str] = Field(default=[], max_length=10)
    mine: bool = False


class ChangeIn(BaseModel):
    kind: str = Field(default="other", max_length=20)
    text: str = Field(max_length=500)
    target: str = Field(default="", max_length=80)
    at: str = Field(default="", max_length=40)


class EditIn(BaseModel):
    facts: dict[str, str] | None = None
    state: Literal["ended", "closed"] | None = None


class CauseIn(BaseModel):
    id: int = 0          # one of the changes, or 0 for a cause that stands in no record
    kind: str = Field(default="", max_length=20)
    text: str = Field(default="", max_length=1000)
    confirmed: bool = True


class ActIn(BaseModel):
    code: str = Field(max_length=40, pattern=r"^[a-z_]+$")
    note: str = Field(default="", max_length=500)
    at: str = Field(default="", max_length=30)


class TextIn(BaseModel):
    text: str = Field(max_length=16000)
    lang: str = Field(default="en", max_length=5)


class AskIn(BaseModel):
    lang: str = Field(default="en", max_length=5)
    draft: str = Field(default="", max_length=16000)


class HookIn(BaseModel):
    url: str = Field(default="", max_length=1000)
    lang: str = Field(default="en", max_length=5)


def attachment(name: str) -> dict:
    return {"Content-Disposition": f"attachment; filename=\"download\"; filename*=UTF-8''{quote(name)}"}


def moment(text: str) -> float | None:
    if not text:
        return None
    try:
        return dt.datetime.fromisoformat(text).timestamp()
    except (ValueError, OverflowError, OSError) as exc:
        raise AIError("bad_input", field="at") from exc


def create_app(autostart: bool = True) -> FastAPI:
    core = Core(APP)
    desk = Desk()
    ask, alert = Ask(core, desk), Alert(LOCALES, desk)
    mcp = mcp_app.create(desk)
    mcp_http = mcp.streamable_http_app(streamable_http_path="/", stateless_http=True, json_response=True)
    port = int(os.environ.get("GENBA_PORT", "8775"))

    @asynccontextmanager
    async def lifespan(_app):
        async with mcp.session_manager.run():
            await asyncio.to_thread(desk.start)
            if autostart:
                await asyncio.to_thread(core.autostart)
            yield
        await asyncio.to_thread(desk.close)
        core.close()

    app = FastAPI(title="PulseWatch AI", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.desk, app.state.ask, app.state.alert = core, desk, ask, alert

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    def brief(i: dict) -> dict:
        return {k: i[k] for k in ("id", "start", "told", "end", "state", "members", "sample")} | {"demo": any(x["mid"] in demo_ids() for x in i["members"])} | {"cause": {k: i["cause"].get(k) for k in ("confirmed", "kind", "text")}}

    def demo_ids() -> set[int]:
        return {m["id"] for m in desk.monitors() if m["demo"]}

    def full(iid: int) -> dict:
        i, back = report.look(desk, iid)
        until = min(i["end"] or time.time(), i["start"] + 6 * 3600)
        return {"incident": i, **{k: back[k] for k in ("found", "candidates", "looked_at", "root", "chain", "start", "own_line", "similar", "after")}, "trace": desk.trace(back["root"]["mid"], i["start"] - max(60, min(3600, (until - i["start"]) * 1.5)), until + 30)}

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(desk.folder), "kinds": KINDS, "scenes": SCENES, "least": LEAST, "port": port, "shown": report.SHOWN}

    # -- now -----------------------------------------------------------------------------------------------------------
    @app.get("/api/now")
    def now():
        rows = []
        for m in desk.monitors():
            s = m["state"]
            rows.append({k: m[k] for k in ("id", "name", "kind", "system", "paused", "every", "needs")} | {"demo": bool(m["demo"]), "status": "paused" if m["paused"] else s.get("status", "wait"), "since": s.get("since"), "last": s.get("last"), "ms": s.get("ms"), "symptom": s.get("symptom", ""), "flapping": bool(s.get("flapping")), "cert": s.get("cert"), "bars": desk.bars(m["id"])})
        some = [i for i in desk.incidents() if not i["sample"]][:20]
        out = []
        for i in some[:3]:
            b = brief(i)
            if i["state"] != "closed":
                back = desk.look_back(i["id"], report.words)
                b |= {"guess": back["candidates"][0] if back["found"] else None, "root": back["root"], "chain": back["chain"], "looked_at": back["looked_at"], "similar": len(back["similar"])}
            out.append(b)
        return {"at": time.time(), "monitors": rows, "incidents": out, "scene": desk.shop.scene, "busy": desk.shop.busy, "sample": desk.meta("samples") == SAMPLE}

    @app.post("/api/play/{scene}")
    def play(scene: str):
        desk.play(scene)
        return {"scene": desk.shop.scene}

    # -- outages ---------------------------------------------------------------------------------------------------------
    @app.get("/api/incidents")
    def incidents():
        return [brief(i) for i in desk.incidents()]

    @app.get("/api/incidents/{iid}")
    def incident(iid: int):
        return full(iid)

    @app.put("/api/incidents/{iid}")
    def incident_edit(iid: int, body: EditIn):
        desk.edit(iid, facts=body.facts, state=body.state)
        return full(iid)

    @app.put("/api/incidents/{iid}/cause")
    def incident_cause(iid: int, body: CauseIn):
        """A person says what it was. Only then is it a cause, and only then can later outages learn from it."""
        i, back = report.look(desk, iid)
        c = next((c for c in back["candidates"] if c["id"] == body.id), None) if body.id else None
        if body.confirmed and body.id and not c:
            raise AIError("change_missing")
        if body.confirmed and not c and not body.text.strip():
            raise AIError("text_missing")
        kind = c["kind"] if c else body.kind if body.kind in KINDS else "other"
        desk.edit(iid, cause_={"confirmed": True, "id": body.id, "kind": kind, "text": body.text.strip() or report.words(c["change"])} if body.confirmed else {})
        if body.confirmed:
            core.store.add_saving(APP, "find_cause", minutes("find_cause"), f"i{iid}")
        else:
            core.store.remove_saving(APP, "find_cause", f"i{iid}")
        return full(iid)

    @app.delete("/api/incidents/{iid}")
    def incident_drop(iid: int):
        desk.forget(iid)
        return {"ok": True}

    @app.post("/api/incidents/{iid}/acts")
    def act(iid: int, body: ActIn):
        desk.act(iid, body.code, body.note, moment(body.at))
        return full(iid)

    @app.delete("/api/incidents/{iid}/acts/{aid}")
    def unact(iid: int, aid: int):
        desk.unact(iid, aid)
        return full(iid)

    # -- papers ------------------------------------------------------------------------------------------------------------
    def tongue(lang: str) -> str:
        return lang if lang in report.FACE else "en"

    def paper(iid: int, kind: str, lang: str) -> dict:
        """A text that a person has saved keeps its language, whatever the screen speaks. Before there was a choice, all were Japanese."""
        i, back = report.look(desk, iid)
        own = i["reports"].get(kind) or ""
        lang = tongue(i["reports"].get(f"{kind}_lang") or "ja" if own else lang)
        fresh = report.draft(kind, i, back, lang)
        text = own or fresh
        return {"kind": kind, "lang": lang, "text": text, "changed": bool(own), "stale": bool(own) and i["reports"].get(f"{kind}_from") != fresh, "checks": report.check(kind, text, i, back, lang), "approved": i["facts"].get("public", "") if kind == "notice" else "", "sample": i["sample"]}

    @app.get("/api/incidents/{iid}/papers/{kind}")
    def paper_get(iid: int, kind: Kind, lang: str = "en"):
        return paper(iid, kind, lang)

    @app.put("/api/incidents/{iid}/papers/{kind}")
    def paper_put(iid: int, kind: Kind, body: TextIn):
        i, back = report.look(desk, iid)
        text = "".join(ch for ch in body.text.replace("\r\n", "\n") if ch in "\n\t" or ord(ch) >= 32)
        desk.edit(iid, reports={kind: text, f"{kind}_lang": tongue(body.lang), f"{kind}_from": report.draft(kind, i, back, tongue(body.lang))}, facts={"public": ""} if kind == "notice" else None)          # another text needs another approval
        return paper(iid, kind, body.lang)

    @app.delete("/api/incidents/{iid}/papers/{kind}")
    def paper_reset(iid: int, kind: Kind, lang: str = "en"):
        desk.edit(iid, reports={kind: "", f"{kind}_from": ""}, facts={"public": ""} if kind == "notice" else None)
        return paper(iid, kind, lang)

    @app.get("/api/incidents/{iid}/papers/{kind}/word")
    def paper_word(iid: int, kind: Kind, lang: str = "en"):
        p = paper(iid, kind, lang)
        if kind == "notice" and not p["approved"]:
            raise AIError("not_approved")
        i, back = report.look(desk, iid)
        if not i["sample"]:
            core.store.add_saving(APP, f"report_{kind}", minutes(f"report_{kind}"), f"i{iid}-{kind}")
        return Response(report.word(kind, p["text"], i, back, p["lang"]), media_type=WORD, headers=attachment(f"{report.title(kind, p['lang'])} {dt.datetime.fromtimestamp(i['start']):%Y-%m-%d}.docx"))

    # -- changes --------------------------------------------------------------------------------------------------------------
    @app.get("/api/changes")
    def changes():
        return {"changes": desk.changes(limit=300), "monitors": [{"id": m["id"], "name": m["name"]} for m in desk.monitors()]}

    @app.post("/api/changes")
    def change_add(body: ChangeIn, by: Literal["person", "hook"] = "person"):
        """Also for scripts: one line at the end of a release writes down that there was one."""
        return {"id": desk.write_change(body.kind, body.text, body.target, moment(body.at), by)}

    @app.delete("/api/changes/{cid}")
    def change_drop(cid: int):
        desk.drop_change(cid)
        return {"ok": True}

    # -- what is watched ---------------------------------------------------------------------------------------------------------
    @app.get("/api/monitors")
    def monitors():
        return desk.monitors()

    @app.post("/api/monitors")
    def monitor_add(body: MonitorIn):
        return {"id": desk.save(body.model_dump())}

    @app.put("/api/monitors/{mid}")
    def monitor_edit(mid: int, body: MonitorIn):
        return {"id": desk.save(body.model_dump(), mid)}

    @app.post("/api/monitors/{mid}/pause")
    def monitor_pause(mid: int, body: dict):
        desk.pause(mid, bool(body.get("on")))
        return {"ok": True}

    @app.delete("/api/monitors/{mid}")
    def monitor_drop(mid: int):
        desk.remove(mid)
        return {"ok": True}

    @app.post("/api/look")
    def look_once(body: MonitorIn):
        """One look, before it is saved."""
        if body.kind == "beat":
            raise AIError("bad_input", field="kind")
        host, p = check.split(body.kind, body.target.strip())
        try:
            where = check.place(check.resolve(host, p))
        except OSError:
            where = "outside"
        if where != "this_pc" and not body.mine:
            raise AIError("not_confirmed")
        r = check.look(body.kind, body.target.strip(), min(body.timeout, 30), body.slow_ms, body.keyword)
        return {"status": r.status, "symptom": r.symptom, "ms": r.ms, "code": r.code, "text": r.text, "cert": r.cert, "facts": r.facts, "place": where, "least": LEAST[where]}

    @app.api_route("/api/beat/{token}", methods=["GET", "POST"])
    def beat(token: str):
        desk.beat(token)
        return {"ok": True}

    @app.get("/api/alert")
    def alert_get():
        return alert.state()

    @app.put("/api/alert")
    def alert_put(body: HookIn):
        return alert.set(body.url, body.lang)

    @app.post("/api/alert/test")
    def alert_test():
        return alert.test()

    # -- AI ------------------------------------------------------------------------------------------------------------------------
    def events(source):
        def lines():
            yield json.dumps({"type": "start", "id": uuid.uuid4().hex}) + "\n"
            try:
                yield json.dumps({"type": "result", **source()}, ensure_ascii=False) + "\n"
            except AIError as exc:
                yield json.dumps({"type": "error", **exc.as_dict()}, ensure_ascii=False) + "\n"
        return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    @app.post("/api/incidents/{iid}/guess")
    def guess(iid: int, body: AskIn):
        desk.incident(iid)
        return events(lambda: ask.guess(iid, tongue(body.lang)))

    @app.post("/api/incidents/{iid}/papers/{kind}/polish")
    def polish(iid: int, kind: Kind, body: AskIn):
        desk.incident(iid)
        return events(lambda: ask.polish(iid, kind, body.draft, tongue(body.lang)))

    # -- sample ---------------------------------------------------------------------------------------------------------------------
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
    mcp_app.announce(port)
    return app
