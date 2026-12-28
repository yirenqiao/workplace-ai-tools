"""The web application."""
from __future__ import annotations

import asyncio
import io
import json
import os
import re
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import Response, StreamingResponse
from pydantic import BaseModel, Field

from ai_core import webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.files import MAX_BYTES
from ai_core.server import STATUS

from . import APP, NAME, __version__, connect, export, forms, mcp_app, pcs, plan, review, topics
from .ai import Ask
from .desk import BASICS, Desk

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
# minutes saved: looking for the evidence of one answer / the look before the file is sent / writing the plan
DEFAULT_MINUTES = {"answer_confirmed": 8, "answers_reviewed": 45, "plan_written": 90}
STATUS.update(project_missing=404, paper_missing=404, form_missing=404, item_missing=404, connect_refused=403, connect_missing=409, connect_failed=502, ai_busy=409, no_papers=409, nothing_to_word=409, pc_windows_only=409, form_type=400, form_write=400)
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SHEET = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
MEDIA = {".xlsx": SHEET, ".docx": WORD, ".csv": "text/csv; charset=utf-8"}


class ProjectIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    base: str | None = Field(default=None, max_length=10)
    hours: float | None = None


class FormIn(BaseModel):
    customer: str | None = Field(default=None, max_length=120)
    due: str | None = Field(default=None, max_length=10)
    sources: bool | None = None
    layout: dict[str, dict | None] | None = None


class AnswerIn(BaseModel):
    state: str | None = Field(default=None, max_length=6)
    choice: str | None = Field(default=None, max_length=200)
    text: str | None = Field(default=None, max_length=6000)
    memo: str | None = Field(default=None, max_length=2000)
    owner: str | None = Field(default=None, max_length=80)
    due: str | None = Field(default=None, max_length=10)


class ReadyIn(BaseModel):
    items: list[int] = Field(max_length=2000)


class SentIn(BaseModel):
    sent: bool


class PaperIn(BaseModel):
    level: str = Field(max_length=20)


class AskIn(BaseModel):
    lang: str = "en"
    confirmed: bool = False
    topic: str = Field(default="", max_length=40)


class ConnectIn(BaseModel):
    app: str = Field(max_length=30)


def attachment(name: str) -> dict:
    return {"Content-Disposition": f"attachment; filename=\"download\"; filename*=UTF-8''{quote(name)}"}


def changed(body: BaseModel) -> dict:
    return {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}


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
        ask.stop()
        core.close()

    app = FastAPI(title=NAME, version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.desk, app.state.ask = core, desk, ask

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    def saved(feature: str, ref: str) -> None:
        core.store.add_saving(APP, feature, minutes(feature), ref)

    def events(source):
        def out():
            yield json.dumps({"type": "start", "id": uuid.uuid4().hex}) + "\n"
            try:
                for event in source():
                    yield json.dumps(event, ensure_ascii=False) + "\n"
            except AIError as exc:
                yield json.dumps({"type": "error", **exc.as_dict()}, ensure_ascii=False) + "\n"
        return StreamingResponse(out(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    async def body_of(file: UploadFile) -> bytes:
        raw = await file.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise AIError("doc_too_big", mb=MAX_BYTES // 1024 ** 2)
        return raw

    @app.get("/api/info")
    def info():
        d = topics.data()
        return {"name": NAME, "version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(desk.folder), "max_mb": MAX_BYTES // 1024 ** 2, "windows": pcs.available(), "form_types": list(forms.SUFFIXES),
                "sources": {"csf": d["csf"], "ncsc": d["ncsc"]}, "titles": {x["id"]: x["title"] for x in [*d["items"], *d["more"]]}, "clauses": list(topics.clauses())}

    # -- companies ------------------------------------------------------------------------------------------
    @app.get("/api/projects")
    def projects():
        return [{k: p[k] for k in ("id", "name", "sample", "base", "hours")} for p in desk.projects()]

    @app.post("/api/projects")
    def project_new(body: ProjectIn):
        return desk.new_project(body.name or "")

    @app.put("/api/projects/{pid}")
    def project_change(pid: int, body: ProjectIn):
        return desk.change_project(pid, changed(body))

    @app.delete("/api/projects/{pid}")
    def project_delete(pid: int):
        desk.delete_project(pid)
        return {"ok": True}

    # -- questionnaires -------------------------------------------------------------------------------------
    def counts(fid: int) -> dict:
        """What a busy person wants to see first: how many are ready to confirm, need a look, or have no evidence."""
        items, found, said = desk.items(fid), desk.findings(fid), desk.answers(fid)
        out = {"all": len(items), "done": 0, "ready": 0, "look": 0, "none": 0}
        for x, f in zip(items, found):
            out["done" if (said.get(x["key"]) or {}).get("state") else f["draft"]["group"]] += 1
        return out

    @app.get("/api/projects/{pid}/forms")
    def form_list(pid: int):
        p = desk.project(pid)
        return {"day": desk.day(pid).isoformat(), "sample": p["sample"], "papers": len(desk.papers(pid)), "forms": [{**{k: f[k] for k in ("id", "kind", "name", "customer", "due", "added", "sent")}, "count": counts(f["id"])} for f in desk.forms(pid)]}

    @app.post("/api/projects/{pid}/forms")
    async def form_add(pid: int, file: UploadFile = File(...)):
        raw = await body_of(file)
        f = await asyncio.to_thread(desk.add_form, pid, file.filename or "form.xlsx", raw)
        return {"id": f["id"], "name": f["name"], "questions": len(f["items"])}

    def card(x: dict, f: dict, a: dict, seal: str) -> dict:
        return {"n": x["n"], "no": x["no"], "section": x["section"], "text": x["text"], "topic": f["topic"], "status": f["status"], "why": f["why"], "group": f["draft"]["group"], "state": a.get("state", ""), "short": (a.get("text") or f["draft"]["text"]).split("\n")[0][:160],
                "read": (a.get("hint") or {}).get("of") == seal, "before": bool(f["before"]), "stale": bool(f["before"] and f["before"]["stale"])}

    @app.get("/api/forms/{fid}")
    def form_one(fid: int):
        f, said = desk.form(fid), desk.answers(fid)
        return {**{k: f[k] for k in ("id", "project", "kind", "name", "customer", "due", "added", "sent", "sources")}, "count": counts(fid), "papers": len(desk.papers(f["project"])), "items": [card(x, g, said.get(x["key"]) or {}, desk.seal(f["project"])) for x, g in zip(desk.items(fid), desk.findings(fid))]}

    @app.put("/api/forms/{fid}")
    def form_change(fid: int, body: FormIn):
        f = desk.change_form(fid, changed(body))
        return {k: f[k] for k in ("id", "customer", "due", "sources")} | {"questions": len(f["items"])}

    @app.delete("/api/forms/{fid}")
    def form_delete(fid: int):
        desk.delete_form(fid)
        return {"ok": True}

    @app.get("/api/forms/{fid}/layout")
    def form_layout(fid: int):
        """The columns that were found, so that a person can correct them."""
        f = desk.form(fid)
        if f["kind"] == BASICS:
            raise AIError("bad_input")
        got = forms.read(f["name"], desk.original(f), f["layout"])
        return {"sheets": got["sheets"], "found": len(got["items"]), "first": [{k: x[k] for k in ("no", "text", "at", "answer", "comment")} for x in got["items"][:3]], "excel": f["name"].lower().endswith(".xlsx")}

    @app.put("/api/forms/{fid}/sent")
    def form_sent(fid: int, body: SentIn):
        return {"sent": desk.handed_over(fid, body.sent)["sent"]}

    @app.post("/api/forms/{fid}/confirm")
    def confirm_ready(fid: int, body: ReadyIn):
        """Confirms several drafts that a person has gone through in the list. Only complete evidence can be confirmed like this, everything else one by one."""
        found, said, items, done = desk.findings(fid), desk.answers(fid), desk.items(fid), 0
        for n in dict.fromkeys(body.items):
            if 0 <= n < len(items) and found[n]["draft"]["group"] == "ready" and not (said.get(items[n]["key"]) or {}).get("state"):
                d, have = found[n]["draft"], said.get(items[n]["key"]) or {}
                desk.answer(fid, n, {"state": d["state"] or "yes", "choice": d["choice"], "text": have.get("text") or d["text"]})
                saved("answer_confirmed", f"answer-{fid}-{n}")
                done += 1
        return {"confirmed": done}

    # -- one question ------------------------------------------------------------------------------------------
    @app.get("/api/forms/{fid}/items/{n}")
    def item_one(fid: int, n: int):
        x, items, found, said = desk.item(fid, n), desk.items(fid), desk.findings(fid), desk.answers(fid)
        f, form = found[n], desk.form(fid)
        a, about = said.get(x["key"]) or {"state": "", "choice": "", "text": "", "memo": "", "owner": "", "due": "", "hint": None}, topics.about(f["topic"])
        if (a["hint"] or {}).get("of") != desk.seal(form["project"]):          # read before the papers changed
            a = {**a, "hint": None}
        twin = [m for m, g in enumerate(found) if m != n and f["topic"] and g["topic"] == f["topic"] and form["kind"] != BASICS]
        open_ = [i["n"] for i in items if not (said.get(i["key"]) or {}).get("state")]
        return {"n": n, "all": len(items), "no": x["no"], "section": x["section"], "text": x["text"], "choices": x["choices"], "at": x.get("at", ""), "kind": form["kind"], "form": form["name"], "customer": form["customer"],
                "topic": f["topic"], "about": {k: about[k] for k in ("title", "ask", "look", "csf", "ncsc", "kind")}, "outcomes": {c: topics.data()["csf"]["outcomes"][c] for c in about["csf"]},
                "found": {k: f[k] for k in ("status", "why", "evidence", "facts", "near")}, "draft": f["draft"], "before": f["before"], "open": f["open"], "answer": {k: a[k] for k in ("state", "choice", "text", "memo", "owner", "due", "hint")},
                "twins": [{"n": m, "no": items[m]["no"], "text": items[m]["text"], "state": (said.get(items[m]["key"]) or {}).get("state", "")} for m in twin][:4], "template": topics.clauses().get(f["topic"]),
                "next_open": next((i for i in open_ if i > n), next((i for i in open_ if i != n), -1))}

    @app.put("/api/forms/{fid}/items/{n}")
    def item_change(fid: int, n: int, body: AnswerIn):
        out = desk.answer(fid, n, changed(body))
        if out["state"]:
            saved("answer_confirmed", f"answer-{fid}-{n}")
        return {k: out[k] for k in ("state", "choice", "text", "memo", "owner", "due", "hint")}

    @app.post("/api/forms/{fid}/items/{n}/read")
    def item_read(fid: int, n: int, body: AskIn):
        def source():
            x, m, f = desk.item(fid, n), desk.material(desk.form(fid)["project"]), desk.findings(fid)[n]
            hits = ask.passages(m, x, f)
            route = core.gateway.plan([{"role": "user", "content": "\n".join(h["text"] for h in hits)}], floor="confidential" if any(h["level"] == "confidential" for h in hits) else "internal")
            if route["needs_confirm"] and not body.confirmed:
                yield {"type": "confirm", **route}
                return
            yield {"type": "route", **{k: v for k, v in route.items() if k != "outgoing"}}
            yield {"type": "hint", "hint": ask.read(fid, n, body.lang, confirmed=body.confirmed)}
        return events(source)

    @app.post("/api/forms/{fid}/items/{n}/word")
    def item_word(fid: int, n: int, body: AskIn):
        desk.item(fid, n)
        return events(lambda: ask.word(fid, n, body.confirmed))

    @app.post("/api/forms/{fid}/clause")
    def clause(fid: int, body: AskIn):
        desk.form(fid)
        return events(lambda: ask.clause(fid, body.topic, body.confirmed))

    @app.post("/api/forms/{fid}/read")
    def read_all(fid: int, body: AskIn):
        desk.form(fid)
        return ask.read_open(fid, body.lang)

    @app.get("/api/reading")
    def reading_state():
        return ask.progress

    @app.delete("/api/reading")
    def reading_stop():
        return ask.stop()

    # -- papers -----------------------------------------------------------------------------------------------
    @app.get("/api/projects/{pid}/papers")
    def papers(pid: int):
        desk.project(pid)
        basics, m, used = desk.basics(pid), desk.material(pid), {}
        for x, f in zip(desk.items(basics["id"]), desk.findings(basics["id"])):
            for doc in {e["doc"] for e in f["evidence"] if e["need"] != "concern"}:
                used.setdefault(doc, []).append(x["no"])
        out = []
        for p in desk.papers(pid):
            paper = m.by_id.get(str(p["id"]))
            out.append({**{k: p[k] for k in ("id", "name", "kind", "level", "added", "sha", "size", "source")}, "used": used.get(str(p["id"]) if paper else "pc", []), "title": paper.title if paper else p["name"], "version": paper.version if paper else "",
                        "draft": paper.draft if paper else False, "units": len(paper.units) if paper else 1})
        return {"papers": out, "apps": connect.apps(), "pcs": m.pcs}

    @app.post("/api/projects/{pid}/papers")
    async def paper_add(pid: int, file: UploadFile = File(...)):
        raw = await body_of(file)
        p = await asyncio.to_thread(desk.add_paper, pid, file.filename or "file.txt", raw)
        return {k: p[k] for k in ("id", "name", "kind", "level")}

    @app.get("/api/projects/{pid}/papers/{paper_id}")
    def paper_one(pid: int, paper_id: int):
        p = desk.paper(pid, paper_id)
        return {k: p[k] for k in ("id", "name", "kind", "level", "text", "source")}

    @app.put("/api/projects/{pid}/papers/{paper_id}")
    def paper_change(pid: int, paper_id: int, body: PaperIn):
        return {"level": desk.paper_level(pid, paper_id, body.level)["level"]}

    @app.delete("/api/projects/{pid}/papers/{paper_id}")
    def paper_delete(pid: int, paper_id: int):
        desk.delete_paper(pid, paper_id)
        return {"ok": True}

    @app.post("/api/projects/{pid}/connect")
    async def connect_app(pid: int, body: ConnectIn):
        desk.project(pid)
        return await asyncio.to_thread(connect.fetch, desk, pid, body.app)

    @app.post("/api/projects/{pid}/pc")
    async def pc_here(pid: int):
        desk.project(pid)
        raw = await asyncio.to_thread(pcs.this_pc)
        p = await asyncio.to_thread(desk.add_paper, pid, "pc.json", raw)
        return {k: p[k] for k in ("id", "name")}

    @app.get("/api/pc_check.zip")
    def pc_tool():
        out = io.BytesIO()
        with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED) as z:
            for path in sorted((HERE / "pc").iterdir()):
                z.write(path, f"pc_check/{path.name}")
        return Response(out.getvalue(), media_type="application/zip", headers=attachment("pc_check.zip"))

    # -- the look before it is sent, the plan --------------------------------------------------------------------
    def target(f: dict) -> date | None:
        return date.fromisoformat(f["due"]) if f["due"] else None

    @app.get("/api/forms/{fid}/review")
    def look(fid: int):
        f, items = desk.form(fid), desk.items(fid)
        points = review.look(f, items, desk.findings(fid), desk.answers(fid), desk.material(f["project"]), target(f))
        return {"points": [{**p, "no": items[p["n"]]["no"] or str(p["n"] + 1) if p["n"] >= 0 else "", "text": items[p["n"]]["text"] if p["n"] >= 0 else "", "params": {**p["params"], **({"other": items[p["params"]["other"]]["no"] or str(p["params"]["other"] + 1)} if "other" in p["params"] else {})}} for p in points], "count": counts(fid)}

    @app.post("/api/forms/{fid}/review")
    def looked(fid: int):
        """Looking alone saves nothing. It counts once a person says that the remarks have been gone through."""
        desk.form(fid)
        saved("answers_reviewed", f"review-{fid}")
        return {"ok": True}

    def figures(fid: int) -> dict:
        f = desk.form(fid)
        p = desk.project(f["project"])
        return plan.summary(desk.items(fid), desk.findings(fid), desk.answers(fid), desk.day(p["id"]), target(f), p["hours"])

    @app.get("/api/forms/{fid}/plan")
    def plan_one(fid: int):
        s, items, found = figures(fid), desk.items(fid), desk.findings(fid)
        every = {n for t in s["tasks"] for n in t["items"]}
        return {**s, "rows": {n: {"no": items[n]["no"] or str(n + 1), "topic": found[n]["topic"], "text": items[n]["text"], "why": found[n]["why"], "status": found[n]["status"]} for n in every}, "clauses": sum(map(len, plan.drafts(items, found, desk.answers(fid)).values()))}

    @app.post("/api/forms/{fid}/plan/report")
    def plan_report(fid: int, body: AskIn):
        lines = facts(fid, body.lang)
        return events(lambda: ask.report(lines, body.lang, body.confirmed))

    def facts(fid: int, lang: str) -> list[str]:
        t, c, s = export.T(lang), counts(fid), figures(fid)
        out = [t("facts.counts", all=c["all"], done=c["done"], ready=c["ready"], look=c["look"], none=c["none"]), t("facts.work", tasks=len(s["tasks"]), hours=f"{s['hours']:g}", per_week=f"{s['per_week']:g}", end=t.day(s["end"]))]
        if s["target"]:
            out.append(t("facts.target", target=t.day(s["target"])) + " " + (t("facts.fits") if s["fits"] else t("facts.late", needed=f"{s['needed_per_week']:g}") if s["needed_per_week"] else t("facts.past")))
        return out + [t("facts.task", i=i, what=t(f"product.{g['product']}"), questions=len(g["items"]), hours=f"{g['hours']:g}") for i, g in enumerate(s["tasks"][:3], 1)]

    # -- files to hand on ---------------------------------------------------------------------------------------------
    def name_of(fid: int, what: str, ending: str) -> dict:
        f = desk.form(fid)
        stem = re.sub(r"\.\w+$", "", f["name"]) or desk.project(f["project"])["name"] + " self-check"
        return attachment(f"{stem} - {what}{ending}")

    @app.get("/api/forms/{fid}/filled")
    def form_filled(fid: int):
        f = desk.form(fid)
        if f["kind"] == BASICS:
            raise AIError("bad_input")
        ending = Path(f["name"]).suffix.lower()
        return Response(export.filled(desk, fid), media_type=MEDIA[ending], headers=name_of(fid, "answered", ending))

    @app.get("/api/forms/{fid}/overview.xlsx")
    def overview_file(fid: int, lang: str = "en"):
        return Response(export.overview(desk, fid, lang), media_type=SHEET, headers=name_of(fid, "overview", ".xlsx"))

    @app.get("/api/forms/{fid}/plan.docx")
    def plan_docx(fid: int, lang: str = "en"):
        data = export.plan_file(desk, fid, figures(fid), lang)
        saved("plan_written", f"plan-{fid}")
        return Response(data, media_type=WORD, headers=name_of(fid, "plan", ".docx"))

    @app.get("/api/forms/{fid}/clauses.docx")
    def clauses_docx(fid: int, lang: str = "en"):
        return Response(export.clause_file(desk, fid, lang), media_type=WORD, headers=name_of(fid, "drafts", ".docx"))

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
    mcp_app.announce(int(os.environ.get("GENBA_PORT", "8771")))
    return app
