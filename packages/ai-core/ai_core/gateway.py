"""The only door to any model. Every application goes through ``Gateway``.

plan()  decides where a request may be processed and shows what would be sent
run()   carries it out: masks, asks for confirmation if needed, streams, audits, falls back

Rules that no setting can change:
* confidential text never goes to a commercial API;
* text that goes outside is masked, and checked once more right before it is sent;
* when a model fails, the caller gets a clear reason and can carry on without AI.
"""
from __future__ import annotations

import time
from collections.abc import Iterator

from . import catalog, keys, pii, providers, sensitivity
from .errors import AIError
from .runtime import LlamaRuntime
from .settings import Settings
from .store import Store


class Gateway:
    def __init__(self, settings: Settings, store: Store, runtime: LlamaRuntime, app: str = "ai-core"):
        self.settings, self.store, self.runtime, self.app = settings, store, runtime, app

    # -- state -----------------------------------------------------------------
    def local_ready(self) -> bool:
        return self.runtime.running()

    def external_ready(self) -> bool:
        s = self.settings
        return bool(s["provider"]) and not s["external_lock"] and bool(keys.load(s["provider"])) \
            and bool(s["provider_model"])

    # -- decision ----------------------------------------------------------------
    def plan(self, messages: list[dict], floor: str = "public", local_only: bool = False) -> dict:
        s = self.settings
        # The whole conversation is judged, because the whole conversation would be sent.
        verdict = sensitivity.classify("\n".join(m["content"] for m in messages if m["role"] != "system"),
                                       floor, s["extra_confidential"])
        level = verdict["level"]
        limit = sensitivity.LEVELS.index(s["external_max"])
        may_leave = (s["engine"] == "auto" and not local_only and not s["external_lock"]
                     and level != "confidential" and sensitivity.LEVELS.index(level) <= limit)
        if s["engine"] == "none":
            destination, why = "none", "engine_none"
        elif may_leave and self.external_ready():
            destination, why = "external", "allowed"
        elif self.local_ready():
            destination = "local"
            why = ("only_local" if s["engine"] == "local" or local_only else
                   "locked" if s["external_lock"] else
                   "confidential" if level == "confidential" else
                   "over_limit" if not may_leave else "no_key")
        else:
            destination = "none"
            why = ("model_loading" if self.runtime.loading else
                   "confidential_no_model" if level == "confidential" and s["engine"] == "auto" else "no_model")
        plan = {"level": level, "reasons": verdict["reasons"], "destination": destination, "why": why,
                "model": self._model_name(destination), "masked": 0, "needs_confirm": False}
        if destination == "external":
            plan["outgoing"], plan["masked"] = self._outgoing(messages)
            plan["needs_confirm"] = bool(s["confirm_external"])
        return plan

    def _model_name(self, destination: str) -> str:
        if destination == "local":
            return catalog.get(self.runtime.model_id)["label"]
        if destination == "external":
            return self.settings["provider_model"]
        return ""

    @staticmethod
    def _outgoing(messages: list[dict]) -> tuple[list[dict], int]:
        out, total = [], 0
        for m in messages:
            text, count = sensitivity.mask(m["content"])
            out.append({"role": m["role"], "content": text})
            total += count
        return out, total

    def _egress_guard(self, outgoing: list[dict]) -> None:
        """Last check, on exactly the text that is about to be sent."""
        if self.settings["external_lock"] or self.settings["engine"] != "auto":
            raise AIError("egress_blocked")
        for m in outgoing:
            if pii.find_spans(m["content"]) or sensitivity.secrets_in(m["content"]):
                raise AIError("egress_blocked")
        joined = "\n".join(m["content"] for m in outgoing if m["role"] != "system")
        if sensitivity.classify(joined, extra=self.settings["extra_confidential"])["level"] == "confidential":
            raise AIError("egress_blocked")

    # -- execution ---------------------------------------------------------------
    def run(self, messages: list[dict], feature: str, floor: str = "public", confirmed: bool = False,
            local_only: bool = False, max_tokens: int = 1024, schema: dict | None = None,
            temperature: float = 0.2) -> Iterator[dict]:
        """Events: route, confirm, delta, usage, error, fallback.

        ``confirm`` means nothing was sent yet: call again with confirmed=True.
        ``error`` means there is no AI answer; the app then shows its answer without AI.
        """
        plan = self.plan(messages, floor, local_only)
        if plan["needs_confirm"] and not confirmed:
            yield {"type": "confirm", **plan}
            return
        yield {"type": "route", **{k: v for k, v in plan.items() if k != "outgoing"}}
        text = "\n".join(m["content"] for m in messages)
        if plan["destination"] == "none":
            self.store.audit(self.app, feature, "none", "", plan["level"], 0, text, None, plan["why"])
            yield {"type": "error", "code": plan["why"], "params": {}}
            return
        if plan["destination"] == "external":
            started, sent_any = time.perf_counter(), False
            try:
                outgoing, masked = self._outgoing(messages)
                self._egress_guard(outgoing)
                s = self.settings
                for event in providers.stream(s["provider"], s["provider_model"], s["provider_url"], outgoing,
                                              max_tokens, schema):
                    sent_any = sent_any or event["type"] == "delta"
                    yield event
                self.store.audit(self.app, feature, "external", plan["model"], plan["level"], masked, text,
                                 round(time.perf_counter() - started, 1))
                return
            except AIError as exc:
                self.store.audit(self.app, feature, "external", plan["model"], plan["level"], plan["masked"], text,
                                 round(time.perf_counter() - started, 1), exc.code)
                if sent_any or not self.local_ready():
                    yield {"type": "error", **exc.as_dict()}
                    return
                yield {"type": "fallback", **exc.as_dict(), "destination": "local", "model": self._model_name("local")}
        started, name = time.perf_counter(), self._model_name("local")
        try:
            for event in self.runtime.stream(messages, max_tokens, temperature, schema):
                yield event
            result = "ok"
        except AIError as exc:
            result = exc.code
            yield {"type": "error", **exc.as_dict()}
        self.store.audit(self.app, feature, "local", name, plan["level"], 0, text,
                         round(time.perf_counter() - started, 1), result)

    def text(self, messages: list[dict], feature: str, **kwargs) -> tuple[str, dict]:
        """Non-streaming convenience. Raises AIError when there is no AI answer."""
        parts, info = [], {}
        for event in self.run(messages, feature, **kwargs):
            if event["type"] == "delta":
                parts.append(event["text"])
            elif event["type"] == "error":
                raise AIError(event["code"], **event["params"])
            elif event["type"] == "confirm":
                raise AIError("needs_confirm")
            else:
                info.update({k: v for k, v in event.items() if k != "type"})
        return "".join(parts), info
