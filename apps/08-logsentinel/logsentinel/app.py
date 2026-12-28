"""LogSentinel AI web application."""
from __future__ import annotations

import asyncio
import datetime as dt
import json
import os
import re
import sys
import uuid
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, File, Form, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from ai_core import webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.server import STATUS

from . import APP, __version__, export, mcp_app, read, report
from .ai import Ask
from .desk import COMPANY, MAX_UPLOAD, STATES, Desk

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
# minutes that the same work takes by hand (assumed; can be changed on the savings page)
DEFAULT_MINUTES = {"log_checked": 30, "report_tech": 60, "report_boss": 30, "report_customer": 60, "report_form": 60}
STATUS.update(case_missing=404, log_missing=404, log_twice=409, not_approved=409, watch_missing=404)
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
Kind = Literal["tech", "boss", "customer", "form"]


class ChangeIn(BaseModel):
    state: str | None = Field(default=None, max_length=20)
    note: str | None = Field(default=None, max_length=2000)
    facts: dict[str, str] | None = None
    seen: bool = False


class ActIn(BaseModel):
    code: str = Field(max_length=40, pattern=r"^[a-z_]+$")
    note: str = Field(default="", max_length=500)
    at: str = Field(default="", max_length=30)


class TextIn(BaseModel):
    text: str = Field(max_length=12000)


class PathIn(BaseModel):
    path: str = Field(max_length=500)
    zone: str = Field(default="", max_length=6)


class KnownIn(BaseModel):
    ip: str = Field(max_length=60)
    note: str = Field(default="", max_length=200)


class AskIn(BaseModel):
    confirmed: bool = False
    lang: str = Field(default="en", max_length=5)
    step: int = 0
    draft: str = Field(default="", max_length=12000)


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
            desk.start()
            if autostart:
                await asyncio.to_thread(core.autostart)
            yield
        await asyncio.to_thread(desk.close)
        core.close()

    app = FastAPI(title="LogSentinel AI", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.desk, app.state.ask = core, desk, ask

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    def brief(i: dict) -> dict:
        c = desk.case(i["key"])
        return {k: i[k] for k in ("key", "got", "kind", "addresses", "accounts", "start", "end", "lines", "hosts", "reasons", "unknown", "entry")} | {"who": i["who"][:5], "state": c["state"], "deeds": len([s for s in i["steps"] if s["weight"] >= 5]), "seen": c["seen"]}

    def full(key: str, lang: str) -> dict:
        """lang: the language of the screen. It decides which law the advice, the deadlines and the papers follow."""
        i, c, law = desk.incident(key), desk.case(key), report.law(lang)
        return {"incident": i, "case": c, "todo": report.todo(i, c["facts"], lang), "hints": report.hints(i), "deadlines": law.deadlines(c["facts"]), "logs": {x["id"]: x["name"] for x in desk.logs()}, "company": desk.company(), "links": law.LINKS, "law": law.LAW}

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(desk.folder), "max_mb": MAX_UPLOAD // 1024 ** 2, "windows": sys.platform == "win32", "states": STATES, "company": COMPANY}

    # -- incidents ---------------------------------------------------------------------------------------------------
    @app.get("/api/incidents")
    def incidents():
        return {"state": desk.state, "totals": desk.totals, "incidents": [brief(i) for i in desk.incidents.values()], "calm": desk.calm, "reviewed": (desk.reviews() or [None])[0], "sample": any(x["sample"] for x in desk.logs()), "watching": sum(bool(x["watch"]) for x in desk.logs())}

    @app.post("/api/review")
    def review():
        r = desk.review()
        core.store.add_saving(APP, "log_checked", minutes("log_checked"), f"day-{r['at'][:10]}")
        return r

    @app.get("/api/reviews")
    def reviews():
        return desk.reviews()

    @app.get("/api/incidents/{key}")
    def incident(key: str, lang: str = "en"):
        desk.change(key, seen=True)
        return full(key, lang)

    @app.put("/api/incidents/{key}")
    def incident_change(key: str, body: ChangeIn, lang: str = "en"):
        facts = {k: v.strip()[:1000] for k, v in (body.facts or {}).items()}
        if facts.get("noticed"):
            try:
                facts["noticed"] = dt.datetime.fromisoformat(facts["noticed"]).isoformat(timespec="minutes")
            except ValueError as exc:
                raise AIError("bad_input", field="noticed") from exc
        if "customer" in facts:          # the text of this language is approved, not the one of another
            facts["customer_lang"] = report.law(lang).LANG
        desk.change(key, body.state, body.note, facts, seen=body.seen)
        return full(key, lang)

    @app.post("/api/incidents/{key}/acts")
    def act(key: str, body: ActIn, lang: str = "en"):
        desk.act(key, body.code, body.note, body.at)
        return full(key, lang)

    @app.delete("/api/incidents/{key}/acts/{aid}")
    def unact(key: str, aid: int, lang: str = "en"):
        desk.unact(key, aid)
        return full(key, lang)

    # -- papers --------------------------------------------------------------------------------------------------------
    def paper(key: str, kind: str, lang: str) -> dict:
        i, c, company, law = desk.incident(key), desk.case(key), desk.company(), report.law(lang)
        body = report.write(kind, i, c, company, desk.logs(), lang)
        return {"kind": kind, "lang": law.LANG, "head": law.HEAD.strip(), "title": law.TITLE[kind], "body": body, "changed": bool(c["reports"].get(report.slot(kind, lang))), "checks": report.check(kind, body, i, c, company, lang) if isinstance(body, str) else [],
                "approved": c["facts"].get("customer", "") if kind == "customer" and c["facts"].get("customer_lang", "ja") == law.LANG else ""}

    @app.get("/api/incidents/{key}/papers/{kind}")
    def paper_get(key: str, kind: Kind, lang: str = "en"):
        return paper(key, kind, lang)

    @app.put("/api/incidents/{key}/papers/{kind}")
    def paper_put(key: str, kind: Literal["boss", "customer"], body: TextIn, lang: str = "en"):
        text = "".join(ch for ch in body.text.replace("\r\n", "\n") if ch in "\n\t" or ord(ch) >= 32)
        desk.change(key, reports={report.slot(kind, lang): text}, facts={"customer": ""} if kind == "customer" else None)          # another text needs another approval
        return paper(key, kind, lang)

    @app.delete("/api/incidents/{key}/papers/{kind}")
    def paper_reset(key: str, kind: Literal["boss", "customer"], lang: str = "en"):
        desk.change(key, reports={report.slot(kind, lang): ""}, facts={"customer": ""} if kind == "customer" else None)
        return paper(key, kind, lang)

    @app.get("/api/incidents/{key}/papers/{kind}/word")
    def paper_word(key: str, kind: Kind, lang: str = "en"):
        p = paper(key, kind, lang)
        if kind == "customer" and not p["approved"]:
            raise AIError("not_approved")
        core.store.add_saving(APP, f"report_{kind}", minutes(f"report_{kind}"), f"{key}-{kind}")
        return Response(report.word(kind, p["body"], desk.company(), lang), media_type=WORD, headers=attachment(f"{p['title']}_{dt.date.today().isoformat()}.docx"))

    @app.get("/api/incidents/{key}/timeline.csv")
    def timeline(key: str, lang: str = "en"):
        return Response(export.timeline(desk.incident(key), desk.logs(), lang), media_type="text/csv; charset=utf-8", headers=attachment(f"{'時系列' if lang == 'ja' else 'Timeline'}_{key}.csv"))

    @app.get("/api/incidents/{key}/block/{form}")
    def block(key: str, form: Literal["nginx", "windows", "plain"], lang: str = "en"):
        return Response(export.blocklist(desk.incident(key), form, lang), media_type="text/plain; charset=utf-8", headers=attachment({"nginx": "deny.conf", "windows": "block.bat.txt", "plain": "addresses.txt"}[form]))

    @app.get("/api/incidents/{key}/evidence.zip")
    def evidence(key: str, lang: str = "en"):
        return Response(export.evidence(desk, key, lang), media_type="application/zip", headers=attachment(f"{'証拠の控え' if lang == 'ja' else 'Evidence'}_{key}_{dt.date.today().isoformat()}.zip"))

    # -- files ------------------------------------------------------------------------------------------------------------
    @app.get("/api/logs")
    def logs():
        return {"logs": desk.logs(), "known": desk.known(), "state": desk.state, "zone": desk.meta("zone") or "uk"}

    @app.post("/api/logs")
    async def logs_add(file: UploadFile = File(...), modified: int = Form(0), zone: str = Form("")):
        raw = await file.read(MAX_UPLOAD + 1)
        year = dt.datetime.fromtimestamp(modified / 1000).year if 6e11 < modified < 4e12 else None          # for lines without a year
        lid = await asyncio.to_thread(desk.add, file.filename or "log.txt", raw, zone, year)
        desk.refresh()
        return {"id": lid}

    @app.delete("/api/logs/{lid}")
    def logs_remove(lid: int):
        desk.remove(lid)
        return {"ok": True}

    @app.put("/api/logs/{lid}")
    def logs_zone(lid: int, body: dict):
        desk.set_zone(lid, str(body.get("zone", "")))
        return {"ok": True}

    @app.put("/api/zone")
    def zone(body: dict):
        desk.set_default_zone(str(body.get("zone", "")))
        return {"ok": True}

    @app.get("/api/logs/{lid}/lines")
    def logs_lines(lid: int, at: int, around: int = 3):
        return desk.lines(lid, at, around)

    @app.post("/api/watch")
    def watch(body: PathIn):
        return {"id": desk.watch(body.path, body.zone)}

    @app.post("/api/this_pc")
    def this_pc():
        """The logins of this Windows PC, last 14 days. Reading them needs administrator rights; nothing is changed."""
        if sys.platform != "win32":
            raise AIError("evtx_only_windows")
        xml = read.wevtutil("qe", "Security", "/f:xml", "/rd:false", "/q:*[System[TimeCreated[timediff(@SystemTime) <= 1209600000] and (" + " or ".join(f"EventID={n}" for n in (4624, 4625, 4720, 4722, 4724, 4728, 4732, 4740, 1102, 4697, 4698, 4648)) + ")]]")
        if "<Event" not in xml:
            raise AIError("pc_no_events")
        lid = desk.add(f"{os.environ.get('COMPUTERNAME', 'PC')}_Security_{dt.date.today().isoformat()}.xml", ("<Events>\n" + re.sub(r"</Event>\s*(?=<Event)", "</Event>\n", xml) + "\n</Events>\n").encode("utf-8"))
        desk.refresh()
        return {"id": lid}

    @app.post("/api/known")
    def known_add(body: KnownIn):
        desk.set_known(body.ip, body.note)
        return desk.known()

    @app.delete("/api/known/{ip:path}")
    def known_drop(ip: str):
        desk.drop_known(ip)
        return desk.known()

    @app.put("/api/company")
    def company(body: dict[str, str]):
        return desk.company(body)

    @app.get("/api/company")
    def company_get():
        return desk.company()

    # -- AI ---------------------------------------------------------------------------------------------------------------
    def events(source):
        def lines():
            yield json.dumps({"type": "start", "id": uuid.uuid4().hex}) + "\n"
            try:
                yield json.dumps({"type": "result", **source()}, ensure_ascii=False) + "\n"
            except AIError as exc:
                yield json.dumps({"type": "error", **exc.as_dict()}, ensure_ascii=False) + "\n"
        return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    @app.post("/api/incidents/{key}/explain")
    def explain(key: str, body: AskIn):
        desk.incident(key)
        return events(lambda: ask.explain(key, body.step, body.lang, body.confirmed))

    @app.post("/api/incidents/{key}/papers/{kind}/polish")
    def polish(key: str, kind: Literal["boss", "customer"], body: AskIn):
        desk.incident(key)
        return events(lambda: ask.polish(key, kind, body.draft, body.lang, body.confirmed))

    # -- sample ------------------------------------------------------------------------------------------------------------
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
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8772")))
    return app
