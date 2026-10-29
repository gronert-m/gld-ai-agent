"""The classifier client for the World Bank maifactory gateway.

This is the classifier's only live transport. The bank's gateway speaks the
OpenAI Responses protocol (that is the API the bank's own sample code calls)
and signs in with a short-lived token from the internal ``itsai`` package,
not an API key. This module is a subclass of
:class:`model_adapter.ModelAdapter`, whose base has no transport of its own,
and it adds ONLY the transport:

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
prompt and the validator plus repair rounds, the same fallback the base class
documents for ``structured_outputs: false``.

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
    assert_no_sampling_params,
)

_READINESS_DIR = Path(__file__).resolve().parent.parent / "readiness"

# Statuses that may be worth one more try; every other status wastes money.
_TRANSIENT_STATUS = frozenset({408, 409, 429})


def _load_wb_auth():
    if str(_READINESS_DIR) not in sys.path:
        sys.path.insert(0, str(_READINESS_DIR))
    import wb_auth  # noqa: PLC0415 - lazy: fixture runs never touch this

    return wb_auth


def count_tokens(usage: Usage | None) -> None:
    """Add one send to the operator's daily meter (shared with the readiness
    chat) and to the token log of GLD_TOKEN_LOG.

    Added (2026-10-29, token log): the body of the ledger block of
    call_once, with the cached input tokens. None is a send with no usage
    block or with no reply: the token log gets a line with the usage
    "missing", and the daily meter does not change. A ledger problem must
    never break a paid call that succeeded, so nothing here raises."""
    try:
        if str(_READINESS_DIR) not in sys.path:
            sys.path.insert(0, str(_READINESS_DIR))
        import usage_ledger  # noqa: PLC0415

        if usage is None:
            usage_ledger.add(0, 0, usage_reported=False)
        else:
            usage_ledger.add(usage.input_tokens, usage.output_tokens,
                             cached_input_tokens=usage.cache_read_input_tokens)
    except Exception:  # noqa: BLE001 - the meter never breaks a call
        pass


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

        The same stable-prefix-first ordering as the base class: the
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
            if role == "assistant":
                # A plain string is the assistant input form the Responses
                # API documents. An output_text part without annotations,
                # id and status matches no input type, and a gateway can
                # refuse the repair request with a 400.
                input_items.append({"role": "assistant", "content": body})
            else:
                input_items.append(
                    {"role": role, "content": [{"type": "input_text", "text": body}]}
                )

        request = {
            "model": self.model_id,
            "instructions": (
                "You classify one survey document at a time and return exactly "
                "one JSON object that matches the given schema. You never "
                "propose a filename. Return ONLY the JSON object, no prose."
            ),
            "input": input_items,
            "max_output_tokens": self.max_output_tokens,
        }
        assert_no_sampling_params(request)
        return request

    # ---- client ----------------------------------------------------------
    def _build_client(self) -> Any:
        # One retry mechanism, the rule the base class states: the SDK's own
        # retries are turned off and the two bounded loops in classify() are
        # the only retries in the system. wb_auth checks WB_TEAM_NAME and the
        # gateway address before it builds a client.
        try:
            wb_auth = _load_wb_auth()
            client = wb_auth.company_client()
        except ModelCallError:
            raise
        except Exception as exc:
            # Everything here folds into the pipeline's own vocabulary: a
            # missing wb_auth module, a missing team name, a refused address
            # or a failed sign-in must surface as the one error type
            # response_provider knows, never a raw traceback.
            raise ModelCallError(f"bank gateway sign-in failed: {exc}") from exc
        return client.with_options(max_retries=0, timeout=self.timeout_seconds)

    # ---- one call --------------------------------------------------------
    def call_once(self, request: dict[str, Any]) -> CallOutcome:
        """Exactly one round trip to the gateway."""
        client = self.client
        if self.budget is not None:
            self.budget.take()

        started = time.monotonic()
        replied = False
        try:
            response = client.responses.create(**request)
            replied = True
        except Exception as exc:  # noqa: BLE001 - classified below
            raise self._classified(exc) from exc
        finally:
            # CHANGED (2026-10-29, token log): a send that gets no reply
            # still gets its line in the token log, with the usage
            # "missing".
            if not replied:
                count_tokens(None)
        # CHANGED (2026-10-29, token log): the reply counts at once, before
        # the checks below. A refused or filtered reply also used tokens.
        count_tokens(self._usage_from(response)
                     if getattr(response, "usage", None) is not None else None)

        latency_ms = int((time.monotonic() - started) * 1000)
        raw = self._response_text(response)
        status = getattr(response, "status", None)
        truncated = False
        details = getattr(response, "incomplete_details", None)
        if status == "incomplete":
            truncated = getattr(details, "reason", None) == "max_output_tokens"

        # A refusal or a filtered response is not a verdict about the
        # document and must never be recorded as one - same rule as the base
        # class. Left unguarded it would read as empty text, burn the repair
        # budget, and end as schema_validation_failed, which blocks the batch
        # while pointing the operator at JSON parsing.
        refusal = self._refusal_text(response)
        if refusal is not None:
            raise ModelCallError(f"model refused the request ({refusal!r})")
        if status == "incomplete" and getattr(details, "reason", None) == "content_filter":
            raise ModelCallError("the gateway content filter removed the model output")
        if status == "failed":
            error = getattr(response, "error", None)
            code = getattr(error, "code", None) or ""
            message = getattr(error, "message", None) or "no error message"
            if str(code) in {"server_error", "rate_limit_exceeded"}:
                raise TransientModelError(f"gateway response failed: {code}: {message}")
            raise ModelCallError(f"gateway response failed: {code}: {message}")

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
        if isinstance(exc, TransientModelError):
            return exc
        if isinstance(exc, ModelCallError):
            return exc
        names = {klass.__name__ for klass in type(exc).__mro__}
        if names & {"APITimeoutError", "APIConnectionError", "RateLimitError"}:
            return TransientModelError(f"{type(exc).__name__}: {exc}")
        code = getattr(exc, "status_code", None)
        if isinstance(code, int) and (code >= 500 or code in _TRANSIENT_STATUS):
            return TransientModelError(f"{type(exc).__name__}: {exc}")
        return ModelCallError(f"{type(exc).__name__}: {exc}")

    # ---- response reading ------------------------------------------------
    @staticmethod
    def _refusal_text(response: Any) -> str | None:
        """The refusal message, when the model declined instead of answering."""
        for item in getattr(response, "output", None) or []:
            if getattr(item, "type", None) != "message":
                continue
            for block in getattr(item, "content", None) or []:
                if getattr(block, "type", None) == "refusal":
                    return getattr(block, "refusal", "") or ""
        return None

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

        details = getattr(usage, "input_tokens_details", None)
        cached = 0
        if details is not None:
            try:
                cached = int(getattr(details, "cached_tokens", 0) or 0)
            except (TypeError, ValueError):
                cached = 0
        return Usage(
            input_tokens=_int("input_tokens"),
            output_tokens=_int("output_tokens"),
            cache_read_input_tokens=cached,
        )

    # ---- attribution -----------------------------------------------------
    def attribution(self) -> dict[str, Any]:
        """What was sent. The base records request knobs this transport
        never sends, so those are overridden to say so."""
        base = super().attribution()
        base["provider"] = "wb_gateway"
        base["thinking"] = "gateway-managed"
        base["effort"] = "not sent (gateway-managed)"
        base["prompt_caching"] = False
        base["structured_outputs"] = False
        base["sampling_parameters"] = "none sent"
        return base
