"""The classifier client for the World Bank maifactory gateway.

The bank's gateway speaks the OpenAI Responses protocol (that is the API the
bank's own sample code calls) and signs in with a short-lived token from the
internal ``itsai`` package, not an API key. This module is a subclass of
:class:`model_adapter.ModelAdapter` that swaps ONLY the transport:

  * ``build_request`` renders the same frozen prompt and the same document
    packet into a Responses-API request. A PDF goes as an ``input_file`` data
    URL; converted text goes as ``input_text``.
  * ``call_once`` sends it through the bank-authenticated OpenAI client and
    classifies that SDK's exceptions into the same transient/fatal vocabulary.

Everything else is inherited unchanged: the prompt rendering, the repair and
transient loops, the JSON extraction that never edits content, the rule that
an exhausted repair cap returns the last INVALID object so the frozen schema
gate fires. The frozen schema is still the gate; this transport does not use
generation-time structured outputs, so the model is held to the schema by the
prompt and the validator plus repair rounds, exactly the fallback the
Anthropic path documents for ``structured_outputs: false``.

Auth lives in Codes/readiness/wb_auth.py and is imported from there, so the
sign-in recipe exists in exactly one place.
"""
from __future__ import annotations

import sys
import time
from pathlib import Path
from typing import Any, Sequence

from model_adapter import (
    CallOutcome,
    ModelAdapter,
    ModelCallError,
    TransientModelError,
    Usage,
)

_READINESS_DIR = Path(__file__).resolve().parent.parent / "readiness"

# Statuses that may be worth one more try; every other status wastes money.
_TRANSIENT_STATUS = frozenset({408, 409, 429})


def _load_wb_auth():
    if str(_READINESS_DIR) not in sys.path:
        sys.path.insert(0, str(_READINESS_DIR))
    import wb_auth  # noqa: PLC0415 - lazy: fixture runs never touch this

    return wb_auth


class GatewayAdapter(ModelAdapter):
    """ModelAdapter with the transport pointed at the bank gateway."""

    # ---- request building ------------------------------------------------
    def build_document_input(self, packet: Any) -> list[dict[str, Any]]:
        """The document itself, as Responses-API content parts."""
        if not isinstance(packet, dict):
            raise ModelCallError(
                "the gateway adapter takes the dict packets handover builds"
            )
        content = packet.get("content") or {}
        kind = packet.get("payload_kind")
        if kind == "document":
            data = content.get("base64", "")
            if not data:
                raise ModelCallError(
                    "packet carries no document bytes; refusing to call the "
                    f"gateway about {packet.get('current_file_name')!r}"
                )
            media = content.get("media_type", "application/pdf")
            return [{
                "type": "input_file",
                "filename": packet.get("current_file_name") or "document.pdf",
                "file_data": f"data:{media};base64,{data}",
            }]
        if kind == "text":
            label = content.get("label", "converted text")
            body = content.get("text", "")
            return [{"type": "input_text", "text": f"[{label}]\n{body}".strip()}]
        raise ModelCallError(
            "packet carries no document content; refusing to call the gateway "
            f"about {packet.get('current_file_name')!r} with nothing attached"
        )

    def build_request(
        self, packet: Any, history: Sequence[dict[str, Any]] = ()
    ) -> dict[str, Any]:
        """The exact kwargs handed to ``client.responses.create``.

        The same stable-prefix-first ordering as the Anthropic path: the
        frozen prompt, then the document, then the per-document file context.
        Repair history is replayed as plain assistant/user text turns.
        """
        stable, per_document = self.render_prompt(packet)
        user_content: list[dict[str, Any]] = [{"type": "input_text", "text": stable}]
        user_content.extend(self.build_document_input(packet))
        user_content.append({"type": "input_text", "text": per_document})

        input_items: list[dict[str, Any]] = [
            {"role": "user", "content": user_content}
        ]
        for turn in history:
            role = turn.get("role", "user")
            body = turn.get("content", "")
            if not isinstance(body, str):
                body = str(body)
            part_type = "output_text" if role == "assistant" else "input_text"
            input_items.append(
                {"role": role, "content": [{"type": part_type, "text": body}]}
            )

        return {
            "model": self.model_id,
            "instructions": (
                "You classify one survey document at a time and return exactly "
                "one JSON object that matches the given schema. You never "
                "propose a filename. Return ONLY the JSON object, no prose."
            ),
            "input": input_items,
            "max_output_tokens": self.max_output_tokens,
        }

    # ---- client ----------------------------------------------------------
    def _build_client(self) -> Any:
        # One retry mechanism, same as the Anthropic path: the SDK's own
        # retries are turned off and the two bounded loops in classify() are
        # the only retries in the system.
        wb_auth = _load_wb_auth()
        try:
            client = wb_auth.company_client()
        except wb_auth.CompanyAuthError as exc:
            raise ModelCallError(f"bank gateway sign-in failed: {exc}") from exc
        return client.with_options(max_retries=0, timeout=self.timeout_seconds)

    # ---- one call --------------------------------------------------------
    def call_once(self, request: dict[str, Any]) -> CallOutcome:
        """Exactly one round trip to the gateway."""
        client = self.client
        if self.budget is not None:
            self.budget.take()

        started = time.monotonic()
        try:
            response = client.responses.create(**request)
        except Exception as exc:  # noqa: BLE001 - classified below
            raise self._classified(exc) from exc

        latency_ms = int((time.monotonic() - started) * 1000)
        raw = self._response_text(response)
        status = getattr(response, "status", None)
        truncated = False
        details = getattr(response, "incomplete_details", None)
        if status == "incomplete":
            truncated = getattr(details, "reason", None) == "max_output_tokens"

        usage = self._usage_from(response)
        with self._usage_lock:
            self._usage_total = self._usage_total + usage

        return CallOutcome(
            raw=raw,
            usage=usage,
            stop_reason=status,
            truncated=truncated,
            latency_ms=latency_ms,
            content=None,  # repair rounds replay the raw text
        )

    @staticmethod
    def _classified(exc: BaseException) -> Exception:
        """The gateway SDK's exceptions, folded into this pipeline's two kinds."""
        names = {klass.__name__ for klass in type(exc).__mro__}
        if names & {"APITimeoutError", "APIConnectionError", "RateLimitError"}:
            return TransientModelError(f"{type(exc).__name__}: {exc}")
        code = getattr(exc, "status_code", None)
        if isinstance(code, int) and (code >= 500 or code in _TRANSIENT_STATUS):
            return TransientModelError(f"{type(exc).__name__}: {exc}")
        if isinstance(exc, ModelCallError):
            return exc
        return ModelCallError(f"{type(exc).__name__}: {exc}")

    # ---- response reading ------------------------------------------------
    @staticmethod
    def _response_text(response: Any) -> str:
        text = getattr(response, "output_text", None)
        if text:
            return str(text)
        parts: list[str] = []
        for item in getattr(response, "output", None) or []:
            if getattr(item, "type", None) != "message":
                continue
            for block in getattr(item, "content", None) or []:
                if getattr(block, "type", None) == "output_text":
                    parts.append(getattr(block, "text", "") or "")
        return "".join(parts)

    @staticmethod
    def _usage_from(response: Any) -> Usage:
        usage = getattr(response, "usage", None)
        if usage is None:
            return Usage()

        def _int(name: str) -> int:
            value = getattr(usage, name, None)
            try:
                return int(value)
            except (TypeError, ValueError):
                return 0

        return Usage(
            input_tokens=_int("input_tokens"),
            output_tokens=_int("output_tokens"),
        )

    # ---- attribution -----------------------------------------------------
    def attribution(self) -> dict[str, Any]:
        base = super().attribution()
        base["provider"] = "wb_gateway"
        base["thinking"] = "gateway-managed"
        base["structured_outputs"] = False
        base["sampling_parameters"] = "none sent"
        return base
