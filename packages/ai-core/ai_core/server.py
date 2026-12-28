"""HTTP interface of ai-core.

/v1/...    OpenAI-compatible, so apps written in Node, Go, Rust or Java can use it directly
/core/...  setup, models, settings, audit log and savings for the shared UI
"""
from __future__ import annotations

import json
import time
import uuid
from datetime import datetime
from urllib.parse import urlparse

from fastapi import APIRouter, FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel, Field

from . import catalog, i18n, keys, memory, providers, registry
from .core import Core
from .errors import AIError

_LOCAL = {"127.0.0.1", "localhost", "::1"}
STATUS = {"unknown_model": 404, "no_download": 404, "setup_busy": 409, "needs_confirm": 409, "egress_blocked": 403,
          "no_model": 503, "confidential_no_model": 503, "engine_none": 503, "model_loading": 503,
          "model_not_running": 503, "model_crashed": 502, "offline": 502, "key_invalid": 502}


class LocalOnly:
    """Rejects requests that did not come from this PC's own pages (DNS rebinding, cross-site calls)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = {k.decode("latin-1"): v.decode("latin-1") for k, v in scope["headers"]}
            host = urlparse("//" + headers.get("host", "")).hostname
            origin = headers.get("origin")
            bad_origin = origin is not None and (
                urlparse(origin).hostname not in _LOCAL or urlparse(origin).netloc != headers.get("host"))
            if host not in _LOCAL or bad_origin:
                await JSONResponse({"error": {"code": "not_local"}}, 403)(scope, receive, send)
                return
        await self.app(scope, receive, send)


def install(app: FastAPI) -> None:
    app.add_middleware(LocalOnly)

    @app.exception_handler(AIError)
    async def _ai_error(request: Request, exc: AIError):
        lang = (request.headers.get("accept-language") or "en").split(",")[0].split("-")[0]
        return JSONResponse({"error": {**exc.as_dict(), "message": i18n.text(lang, f"error.{exc.code}", **exc.params)}},
                            STATUS.get(exc.code, 400))


class SetupIn(BaseModel):
    model: str
    accept_license: bool
    purpose: str = "fast"
    check: bool = True
    lang: str = Field("en", max_length=8)


class KeyIn(BaseModel):
    key: str = Field(min_length=8, max_length=500)


class PlanIn(BaseModel):
    text: str = Field(max_length=200_000)
    floor: str = "public"


class Message(BaseModel):
    role: str
    content: str


class ChatIn(BaseModel):
    messages: list[Message] = Field(min_length=1)
    model: str = ""
    stream: bool = False
    max_tokens: int = Field(1024, ge=1, le=32000)
    temperature: float = Field(0.2, ge=0, le=2)
    # extensions of ai-core
    feature: str = "api"
    sensitivity: str = "public"
    confirmed: bool = False


def create_router(core: Core) -> APIRouter:
    r = APIRouter()

    @r.get("/core/status")
    def status():
        return core.status()

    @r.get("/core/hardware")
    def hardware(refresh: bool = False):
        return core.hardware(refresh)

    @r.get("/core/recommend")
    def recommend():
        return core.recommend()

    @r.get("/core/search-models")
    def search_models():
        return [{**{k: m[k] for k in ("id", "label", "size", "license", "license_url")}, "installed": catalog.installed(m), "chosen": core.settings["search_model"] == m["id"]} for m in catalog.search_models()]

    @r.post("/core/setup")
    def setup(body: SetupIn):
        if not body.accept_license:
            raise AIError("license_not_accepted")
        core.health.lang = body.lang
        core.begin_setup(body.model, body.check, body.purpose if body.purpose in ("deep", "search") else "fast")
        return core.status()

    @r.post("/core/downloads/{job_id}/{action}")
    def download_action(job_id: str, action: str):
        job = core.downloads.get(job_id)
        if action == "pause":
            job.pause()
        elif action == "cancel":
            job.cancel()
        else:
            raise AIError("unknown_action")
        return job.status()

    @r.post("/core/models/{model_id}/start")
    def start(model_id: str):
        if not catalog.installed(catalog.get(model_id)):
            raise AIError("model_missing", model=catalog.get(model_id)["label"])
        core.begin_setup(model_id, check=False)
        return core.status()

    @r.delete("/core/models/{model_id}")
    def remove(model_id: str):
        core.remove_model(model_id)
        return core.recommend()

    @r.post("/core/health")
    def health_start(lang: str = "en"):
        core.health.lang = lang if core.health.lang != lang and not core.health.busy() else core.health.lang
        core.health.start()
        return core.health.status()

    @r.get("/core/health")
    def health():
        return core.health.status()

    @r.get("/core/settings")
    def settings():
        data = core.settings.all()
        data["keys"] = {p: bool(keys.load(p)) for p in ("anthropic", "openai", "gemini", "compatible")}
        return data

    @r.put("/core/settings")
    def settings_put(changes: dict):
        core.settings.update(changes)
        return settings()

    @r.put("/core/keys/{provider}")
    def key_put(provider: str, body: KeyIn):
        if provider not in ("anthropic", "openai", "gemini", "compatible"):
            raise AIError("bad_setting", name="provider")
        return {"stored": keys.save(provider, body.key.strip())}

    @r.delete("/core/keys/{provider}")
    def key_delete(provider: str):
        keys.delete(provider)
        return {"stored": None}

    @r.get("/core/provider-models")
    def provider_models():
        """Also serves as the connection test: only the key is sent, no text."""
        s = core.settings
        if s["external_lock"]:
            raise AIError("egress_blocked")
        return {"models": _list_provider_models(s["provider"], s["provider_url"])}

    @r.post("/core/plan")
    def plan(body: PlanIn):
        floor = body.floor if body.floor in ("public", "internal", "confidential") else "internal"
        return core.gateway.plan([{"role": "user", "content": body.text}], floor)

    @r.get("/core/audit")
    def audit(limit: int = 200):
        return {"rows": core.store.audit_rows(max(1, min(limit, 1000))), "summary": core.store.audit_summary()}

    @r.get("/core/savings")
    def savings(month: str = ""):
        return core.store.savings(month or datetime.now().strftime("%Y-%m"), core.settings["hourly_wage"])

    @r.post("/core/memory/forget")
    def memory_forget(body: dict):
        """「聞き直す」: StrataDB must not give this answer again. The page then asks once more."""
        return {"ok": memory.forget(core.app, str(body.get("id", "")), str(body.get("log", "")))}

    @r.get("/core/apps")
    def apps():
        return registry.all_apps()

    # -- OpenAI-compatible ---------------------------------------------------
    @r.get("/v1/models")
    def v1_models():
        rows = [{"id": m["id"], "object": "model", "owned_by": "local"} for m in catalog.models() if catalog.installed(m)]
        return {"object": "list", "data": rows}

    @r.post("/v1/chat/completions")
    def v1_chat(body: ChatIn):
        floor = body.sensitivity if body.sensitivity in ("public", "internal", "confidential") else "internal"
        events = core.gateway.run([m.model_dump() for m in body.messages], body.feature[:60], floor=floor,
                                  confirmed=body.confirmed, max_tokens=body.max_tokens, temperature=body.temperature)
        base = {"id": "chatcmpl-" + uuid.uuid4().hex[:24], "created": int(time.time()), "model": body.model or "ai-core"}
        if not body.stream:
            text, route, usage = [], {}, {}
            for e in events:
                if e["type"] == "delta":
                    text.append(e["text"])
                elif e["type"] == "error":
                    raise AIError(e["code"], **e["params"])
                elif e["type"] == "confirm":
                    raise AIError("needs_confirm")
                elif e["type"] == "usage":
                    usage = e
                else:
                    route.update({k: v for k, v in e.items() if k != "type"})
            prompt, completion = usage.get("prompt_tokens") or 0, usage.get("completion_tokens") or 0
            return {**base, "object": "chat.completion", "route": route,
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": "".join(text)},
                                 "finish_reason": usage.get("finish", "stop")}],
                    "usage": {"prompt_tokens": prompt, "completion_tokens": completion, "total_tokens": prompt + completion}}

        def sse():
            for e in events:
                chunk = {**base, "object": "chat.completion.chunk", "choices": [{"index": 0, "delta": {}, "finish_reason": None}]}
                if e["type"] == "delta":
                    chunk["choices"][0]["delta"] = {"content": e["text"]}
                elif e["type"] == "usage":
                    chunk["choices"][0]["finish_reason"] = e.get("finish", "stop")
                elif e["type"] in ("error", "confirm"):
                    chunk = {"error": {"code": e.get("code", "needs_confirm"), "params": e.get("params", {})}}
                else:
                    chunk["route"] = {k: v for k, v in e.items() if k != "type"}
                yield f"data: {json.dumps(chunk, ensure_ascii=False)}\n\n"
            yield "data: [DONE]\n\n"

        return StreamingResponse(sse(), media_type="text/event-stream")

    return r


def _list_provider_models(provider: str, url: str) -> list[str]:
    if not provider:
        raise AIError("key_missing")
    return providers.list_models(provider, url)


def create_app() -> FastAPI:
    """Stand-alone service for apps that are not written in Python."""
    from contextlib import asynccontextmanager
    core = Core()

    @asynccontextmanager
    async def lifespan(_app):
        core.autostart()
        yield
        core.close()

    app = FastAPI(title="ai-core", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    install(app)
    app.include_router(create_router(core))
    return app
