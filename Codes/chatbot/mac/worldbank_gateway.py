"""Reuse WBA authentication while retaining the Mac task/tool runtime."""
import os
from types import SimpleNamespace

import gld_settings
import wb_auth
from chat_protocol import chat_response
from model_catalog import describe
from model_runtime import ModelRuntime


def configuration():
    return (wb_auth.gateway_base_url(), wb_auth.team_name(), wb_auth.sign_in_method(),
            wb_auth.company_model(), gld_settings.get("MAIFACTORY_API", "responses").lower())


class WorldBankGateway(ModelRuntime):
    gateway_id = "worldbank"
    gateway_label = "World Bank MyFactory"
    usage_provider = "wb_gateway"
    connection_policy = "World Bank gateway only, using GLD settings. Local token usage is not a credit balance."

    def __init__(self, usage_ledger=None):
        super().__init__(usage_ledger)
        self.state["message"] = "Connect using your existing GLD App or Desktop settings."
        self.api = "responses"
        self.configuration = None

    def connect(self, mode="configured"):
        if not self.lock.acquire(blocking=False):
            return
        try:
            self.close()
            self.state = {"connected": False, "pending": True, "message": "Connecting to World Bank MyFactory"}
            if mode not in {"configured", "application", "desktop"}:
                raise ValueError("Unsupported sign-in mode")
            if mode != "configured":
                os.environ["GLD_GATEWAY_SIGN_IN"] = "app" if mode == "application" else "desktop"
            self.api = gld_settings.get("MAIFACTORY_API", "responses").lower()
            if self.api not in {"responses", "chat"}:
                raise ValueError("MAIFACTORY_API must be responses or chat")
            self.client = wb_auth.shared_client()
            self.model = wb_auth.company_model()
            self.configuration = configuration()
            self.models = [{**describe(self.model, self.model, default=True), "api": self.api}]
            self.state = {"connected": True, "pending": False, "model": self.model,
                          "message": f"World Bank MyFactory connected ({wb_auth.sign_in_method()}, {self.api})."}
        except Exception:
            self.close()
            self.state = {"connected": False, "pending": False,
                          "message": "GLD gateway sign-in failed. Check gld configure, your Bank network and App/Desktop access. No other gateway was tried."}
        finally:
            self.lock.release()

    def model_catalog(self, refresh=False):
        return {"models": self.models, "default": self.model, "pending": [],
                "notice": "Using the model configured for WBA in GLD settings.",
                "auto": {"strategy": "configured-gld-model"}}

    def _prepare_request(self, request):
        result = dict(request)
        for key in ("conversation", "include", "truncation"):
            result.pop(key, None)
        result["store"] = False
        if isinstance(result.get("tool_choice"), dict):
            result["tool_choice"] = "auto"
        return result

    def _response_client(self):
        if configuration() != self.configuration:
            raise RuntimeError("GLD gateway settings changed. Reconnect before continuing; no model request was sent.")
        self.client = wb_auth.shared_client()
        if self.api == "chat":
            # No fake token stream: completed chat replies retain the same
            # tool loop, context compaction, approvals and usage capture.
            return SimpleNamespace(responses=SimpleNamespace(create=lambda **kw: chat_response(self.client, **kw)))
        return self.client

    def _task_response(self, control, usage_purpose=None, **request):
        try:
            return super()._task_response(control, usage_purpose, **request)
        except Exception as exc:
            if getattr(exc, "status_code", None) != 401:
                raise
            self.client = wb_auth.shared_client(expired=self.client)
            return super()._task_response(control, usage_purpose, **request)

    def close(self):
        # shared_client belongs to wb_auth, not this runtime or a helper turn.
        self.client = None
        self.models, self.model = [], None
