"""HoshiCheck web application."""
from __future__ import annotations

import asyncio
import io
import json
import os
import uuid
import zipfile
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from urllib.parse import quote

from fastapi import FastAPI, File, UploadFile
from fastapi.responses import FileResponse, Response, StreamingResponse
from pydantic import BaseModel, Field

from ai_core import webapp
from ai_core.core import Core
from ai_core.errors import AIError
from ai_core.files import MAX_BYTES
from ai_core.server import STATUS

from . import APP, __version__, connect, draft, export, mcp_app, official, pcs, plan, review
from .ai import Ask
from .desk import Desk

HERE = Path(__file__).resolve().parent
LOCALES = HERE / "locales"
# minutes saved: looking for the evidence of one check / filling in the sheet / the look before it is handed on / writing the plan
DEFAULT_MINUTES = {"check_evidence": 10, "sheet_filled": 120, "sheet_reviewed": 60, "plan_written": 120}
STATUS.update(project_missing=404, paper_missing=404, check_missing=404, connect_refused=403, connect_missing=409, connect_failed=502, ai_busy=409, no_papers=409, pc_windows_only=409)
WORD = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
SHEET = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"


class ProjectIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    base: str | None = Field(default=None, max_length=10)
    target: str | None = Field(default=None, max_length=10)
    hours: float | None = None
    about: dict[str, str] | None = None
    scope: dict[str, str] | None = None


class AnswerIn(BaseModel):
    state: str | None = Field(default=None, max_length=5)
    reason: str | None = Field(default=None, max_length=1000)
    answers: dict[str, str] | None = None
    memo: str | None = Field(default=None, max_length=2000)
    owner: str | None = Field(default=None, max_length=80)
    due: str | None = Field(default=None, max_length=10)


class PaperIn(BaseModel):
    level: str = Field(max_length=20)


class AskIn(BaseModel):
    lang: str = "ja"
    confirmed: bool = False


class ConnectIn(BaseModel):
    app: str = Field(max_length=30)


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
            if autostart:
                await asyncio.to_thread(core.autostart)
            yield
        ask.stop()
        core.close()

    app = FastAPI(title="HoshiCheck", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.core, app.state.desk, app.state.ask = core, desk, ask

    def minutes(feature: str) -> float:
        return core.settings["minutes"].get(feature, DEFAULT_MINUTES[feature])

    def saved(feature: str, ref: str) -> None:
        core.store.add_saving(APP, feature, minutes(feature), ref)

    def events(source):
        def lines():
            yield json.dumps({"type": "start", "id": uuid.uuid4().hex}) + "\n"
            try:
                for event in source():
                    yield json.dumps(event, ensure_ascii=False) + "\n"
            except AIError as exc:
                yield json.dumps({"type": "error", **exc.as_dict()}, ensure_ascii=False) + "\n"
        return StreamingResponse(lines(), media_type="application/x-ndjson", headers={"Cache-Control": "no-store"})

    async def body_of(file: UploadFile) -> bytes:
        raw = await file.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise AIError("doc_too_big", mb=MAX_BYTES // 1024 ** 2)
        return raw

    @app.get("/api/info")
    def info():
        return {"version": __version__, "minutes": {k: minutes(k) for k in DEFAULT_MINUTES}, "data_dir": str(desk.folder), "max_mb": MAX_BYTES // 1024 ** 2, "sheet": desk.sheet_info(), "windows": pcs.available()}

    # -- self-assessments -------------------------------------------------------------------------------
    @app.get("/api/projects")
    def projects():
        return [{k: p[k] for k in ("id", "name", "sample")} for p in desk.projects()]

    @app.post("/api/projects")
    def project_new(body: ProjectIn):
        return desk.new_project(body.name or "")

    @app.put("/api/projects/{pid}")
    def project_change(pid: int, body: ProjectIn):
        return desk.change_project(pid, {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None})

    @app.delete("/api/projects/{pid}")
    def project_delete(pid: int):
        desk.delete_project(pid)
        return {"ok": True}

    def card(c: dict, found: dict, said: dict) -> dict:
        a = said.get(c["key"]) or {}
        g = plan.about(c["key"])
        return {"key": c["key"], "no": c["no"], "title": g["title"], "kind": g["kind"], "product": g["product"], "met": c["met"], "state": a.get("state", ""), "found": found[c["key"]]["status"], "why": found[c["key"]]["why"],
                "evidence": sum(e["need"] != "concern" for e in found[c["key"]]["evidence"]), "hint": bool((a.get("hint") or {}).get("quotes")), "answered": bool(c["questions"]) and all(a.get("answers", {}).get(str(q["row"]), "").strip() for q in c["questions"]), "asks": len(c["questions"])}

    @app.get("/api/projects/{pid}")
    def project_one(pid: int):
        p, form, found, said = desk.project(pid), desk.sheet(), desk.findings(pid), desk.answers(pid)
        cards = [card(c, found, said) for c in form["checks"]]
        areas: dict[str, dict] = {}
        for c, k in zip(form["checks"], cards):
            area = areas.setdefault(c["area_no"], {"no": c["area_no"], "name": c["area"], "reqs": {}})
            area["reqs"].setdefault(c["req"], {"no": c["req"], "name": c["req_name"], "text": c["req_text"], "checks": []})["checks"].append(k)
        return {**p, "day": desk.day(pid).isoformat(), "papers": len(desk.papers(pid)), "areas": [{**a, "reqs": list(a["reqs"].values())} for a in areas.values()]}

    # -- one check ------------------------------------------------------------------------------------------
    @app.get("/api/projects/{pid}/checks/{key}")
    def check_one(pid: int, key: str):
        form, found, said, m = desk.sheet(), desk.findings(pid), desk.answers(pid), desk.material(pid)
        keys = [c["key"] for c in form["checks"]]
        if key not in keys:
            raise AIError("check_missing")
        i = keys.index(key)
        c = form["checks"][i]
        a = said.get(key) or {"state": "", "reason": "", "answers": {}, "memo": "", "owner": "", "due": "", "hint": None}
        return {**{k: c[k] for k in ("key", "no", "area", "req", "req_name", "req_text", "criterion", "met", "how")}, "questions": [{**q, "row": str(q["row"]), "kind": draft.kind(q["text"])} for q in c["questions"]], "title": plan.about(key)["title"], "kind": plan.about(key)["kind"], "product": plan.about(key)["product"],
                "found": found[key], "drafts": draft.answers(c, found[key], m), "answer": a, "condition": review.CONDITIONS.get(c["no"], ""), "template": plan.clauses().get(key, ""), "before": keys[i - 1] if i else "", "after": keys[i + 1] if i + 1 < len(keys) else ""}

    @app.put("/api/projects/{pid}/checks/{key}")
    def check_change(pid: int, key: str, body: AnswerIn):
        out = desk.answer(pid, key, {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None})
        if out["state"]:
            saved("check_evidence", f"check-{pid}-{key}")
        return out

    @app.post("/api/projects/{pid}/accept")
    def accept(pid: int):
        """Takes over what is fully backed by papers: the drafts as answers. The decision itself is left to a person, one by one."""
        form, found, said, m = desk.sheet(), desk.findings(pid), desk.answers(pid), desk.material(pid)
        n = 0
        for c in form["checks"]:
            have = (said.get(c["key"]) or {}).get("answers", {})
            new = {row: text for row, text in draft.answers(c, found[c["key"]], m).items() if not have.get(row, "").strip()}
            if new:
                desk.answer(pid, c["key"], {"answers": new})
                n += len(new)
        return {"filled": n}

    @app.post("/api/projects/{pid}/checks/{key}/read")
    def check_read(pid: int, key: str, body: AskIn):
        def source():
            c = next((c for c in desk.sheet()["checks"] if c["key"] == key), None)
            if c is None:
                raise AIError("check_missing")
            hits = ask.passages(desk.material(pid), c, desk.findings(pid)[key])
            route = core.gateway.plan([{"role": "user", "content": "\n".join(h["text"] for h in hits)}], floor="confidential" if any(h["level"] == "confidential" for h in hits) else "internal")
            if route["needs_confirm"] and not body.confirmed:
                yield {"type": "confirm", **route}
                return
            yield {"type": "route", **{k: v for k, v in route.items() if k != "outgoing"}}
            yield {"type": "hint", "hint": ask.read(pid, key, confirmed=body.confirmed)}
        return events(source)

    @app.post("/api/projects/{pid}/checks/{key}/clause")
    def check_clause(pid: int, key: str, body: AskIn):
        desk.project(pid)
        return events(lambda: ask.clause(pid, key, body.confirmed))

    @app.post("/api/projects/{pid}/read")
    def read_all(pid: int):
        desk.project(pid)
        return ask.read_open(pid)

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
        found, m = desk.findings(pid), desk.material(pid)
        used: dict[str, list[str]] = {}
        for key, f in found.items():
            for e in f["evidence"]:
                if e["need"] != "concern" and key not in used.setdefault(e["doc"], []):
                    used[e["doc"]].append(key)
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

    # -- the look of the confirming person, the plan ------------------------------------------------------------
    def target(p: dict) -> date | None:
        return date.fromisoformat(p["target"]) if p["target"] else None

    @app.get("/api/projects/{pid}/review")
    def look(pid: int):
        p, form = desk.project(pid), desk.sheet()
        points = review.look(p, form["checks"], desk.findings(pid), desk.answers(pid), form["scope"], desk.material(pid), target(p))
        return {"points": points, "decided": sum(bool(a["state"]) for a in desk.answers(pid).values()), "checks": len(form["checks"])}

    @app.post("/api/projects/{pid}/review")
    def looked(pid: int):
        """Looking alone saves nothing. It counts once a person says that the remarks have been gone through."""
        desk.project(pid)
        saved("sheet_reviewed", f"review-{pid}")
        return {"ok": True}

    def figures(pid: int) -> dict:
        p, form = desk.project(pid), desk.sheet()
        return plan.summary(form["checks"], desk.findings(pid), desk.answers(pid), desk.day(pid), target(p), p["hours"])

    @app.get("/api/projects/{pid}/plan")
    def plan_one(pid: int):
        titles = {c["key"]: plan.about(c["key"])["title"] for c in desk.sheet()["checks"]}
        found = desk.findings(pid)
        s = figures(pid)
        return {**s, "titles": titles, "why": {k: found[k]["why"] for t in s["tasks"] for k in t["keys"]}, "status": {k: found[k]["status"] for t in s["tasks"] for k in t["keys"]}}

    @app.post("/api/projects/{pid}/plan/report")
    def plan_report(pid: int, body: AskIn):
        desk.project(pid)
        return events(lambda: ask.report(pid, facts(pid), body.lang, body.confirmed))

    def facts(pid: int) -> list[str]:
        s, said, form = figures(pid), desk.answers(pid), desk.sheet()
        t = export.T("ja")
        n = {k: sum((said.get(c["key"]) or {}).get("state", "") == k for c in form["checks"]) for k in ("ok", "ng", "out", "")}
        out = [f"点検した項目は全部で{len(form['checks'])}個。適合{n['ok']}個、不適合{n['ng']}個、対象外{n['out']}個、まだ決めていないもの{n['']}個。",
               f"残りの作業は{len(s['tasks'])}件、合わせて{s['hours']:g}時間（仮定）。週に{s['per_week']:g}時間かけると、{t.day(s['end'])}に終わる。"]
        if s["target"]:
            out.append(f"申請の目標日は{t.day(s['target'])}。" + ("今の進め方で間に合う。" if s["fits"] else f"今の進め方では間に合わない。間に合わせるには、週に{s['needed_per_week']:g}時間が必要。" if s["needed_per_week"] else "目標日を過ぎている。"))
        for i, g in enumerate(s["tasks"][:3], 1):
            what = t("product." + g["product"])
            out.append(f"{i}番目にすること：{what}。{g['criteria']}個の評価基準に関係し、{g['hours']:g}時間かかる。")
        return out

    # -- files to hand on ---------------------------------------------------------------------------------------------
    def name_of(pid: int, what: str, ending: str) -> dict:
        return attachment(f"{desk.project(pid)['name']}_{what}{ending}")

    @app.get("/api/projects/{pid}/sheet.xlsx")
    def sheet_file(pid: int):
        data = export.sheet(desk, pid)
        saved("sheet_filled", f"sheet-{pid}")
        return Response(data, media_type=SHEET, headers=name_of(pid, "アセスメントシート", ".xlsx"))

    @app.get("/api/projects/{pid}/plan.docx")
    def plan_docx(pid: int, lang: str = "ja"):
        data = export.plan_file(desk, pid, figures(pid), lang)
        saved("plan_written", f"plan-{pid}")
        return Response(data, media_type=WORD, headers=name_of(pid, {"zh": "改善计划", "en": "plan"}.get(lang, "改善計画書"), ".docx"))

    @app.get("/api/projects/{pid}/clauses.docx")
    def clauses_docx(pid: int, lang: str = "ja"):
        return Response(export.clause_file(desk, pid, lang), media_type=WORD, headers=name_of(pid, "条文の案", ".docx"))

    @app.get("/api/projects/{pid}/evidence.csv")
    def evidence_csv(pid: int, lang: str = "ja"):
        return Response(export.evidence_list(desk, pid, lang), media_type="text/csv; charset=utf-8", headers=name_of(pid, "証拠一覧", ".csv"))

    @app.get("/api/projects/{pid}/sealed")
    def sealed(pid: int):
        desk.project(pid)
        return desk.sealed(pid)

    @app.post("/api/projects/{pid}/sealed")
    async def seal(pid: int, file: UploadFile = File(...)):
        raw = await body_of(file)
        return await asyncio.to_thread(desk.seal, pid, file.filename or "sheet.pdf", raw)

    @app.post("/api/projects/{pid}/sealed/check")
    async def seal_check(pid: int, file: UploadFile = File(...)):
        raw = await body_of(file)
        return await asyncio.to_thread(desk.check_seal, pid, raw)

    @app.delete("/api/projects/{pid}/sealed/{seal_id}")
    def unseal(pid: int, seal_id: int):
        desk.unseal(pid, seal_id)
        return {"ok": True}

    # -- the official sheet ------------------------------------------------------------------------------------------------
    @app.get("/api/official")
    def official_file():
        return FileResponse(official.SHEET, media_type=SHEET, headers=attachment(official.SHEET.name))

    @app.get("/api/official/scope")
    def official_scope():
        return desk.sheet()["scope"]

    @app.post("/api/official")
    async def official_new(file: UploadFile = File(...)):
        raw = await body_of(file)
        return await asyncio.to_thread(desk.new_sheet, file.filename or "sheet.xlsx", raw)

    @app.delete("/api/official")
    def official_old():
        return desk.old_sheet()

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
