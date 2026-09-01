"""The thin model client for the GLD document-review classifier.

This module owns exactly one thing: turning a prepared content packet into one
raw classifier-output dict, by calling a multimodal model that READS THE
DOCUMENT ITSELF. It contains no filing logic, no name assembly, and no
decisions. Everything it returns goes straight through the frozen schema gate
in ``classify.py``, unchanged.

Five rules shape every line below.

1. **The model never emits a filename.** The injected reference blocks
   deliberately withhold ``filename_prefix``; deterministic code assembles the
   name from the parts the model proposes.
2. **No sampling parameters, ever.** ``temperature``, ``top_p`` and ``top_k``
   are removed on the current model family and return HTTP 400. There is no
   config key for them and :func:`assert_no_sampling_params` fails loudly if one
   ever appears in a built request.
3. **The output is constrained, not coaxed.** The frozen
   ``ai_classifier_output.schema.json`` is passed as a structured-output format
   (``output_config.format``), so the model is held to the schema at generation
   time. The schema gate in ``classify.py`` still runs afterwards; the
   constraint is a cost saving, never a replacement for validation.
4. **Never fabricate a passing object.** When the repair cap is exhausted the
   LAST INVALID object is returned. ``classify.py`` then raises
   ``schema_validation_failed``, whose contract action is ``block_batch``. No
   code path here builds a dict that would satisfy the validator.
5. **One retry mechanism.** The SDK's own retry loop is turned off with
   ``max_retries=0``; the two bounded loops in :meth:`ModelAdapter.classify`
   (repair, transient) are the only retries in the system.

The client is imported lazily and constructed only when a call is actually
made, so importing this module never requires the SDK and never touches the
network.
"""
from __future__ import annotations

import base64
import json
import os
import random
import re
import threading
import time
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import Any, Callable, Sequence

# --- defaults -------------------------------------------------------------
# The exact model id string. No date suffix: current Claude ids are complete as
# published.
DEFAULT_MODEL_ID = "claude-opus-5"
DEFAULT_MAX_OUTPUT_TOKENS = 16000
DEFAULT_EFFORT = "high"
# Matches the SDK's own default. A non-streaming Opus 5 call with adaptive
# thinking over a multi-page PDF can run for minutes, and a client-side timeout
# does not stop the server: it finishes and bills the generation we discarded,
# then our transient loop pays for it again.
DEFAULT_TIMEOUT_SECONDS = 600.0
DEFAULT_REPAIR_ATTEMPTS = 1
DEFAULT_TRANSIENT_ATTEMPTS = 3
DEFAULT_BACKOFF_INITIAL = 1.0
DEFAULT_BACKOFF_MULTIPLIER = 2.0
DEFAULT_BACKOFF_MAX = 30.0
DEFAULT_BACKOFF_JITTER = 0.25
DEFAULT_API_KEY_ENV = "ANTHROPIC_API_KEY"

# Sampling parameters are REMOVED on the current model family (Opus 5, 4.8,
# 4.7, Sonnet 5, Fable 5) and return HTTP 400. This module must never send one.
FORBIDDEN_REQUEST_KEYS = ("temperature", "top_p", "top_k")

# One sentence. Every substantive instruction lives in the prompt file, so the
# system string stays byte-stable across documents and across prompt edits.
ROLE_SENTENCE = (
    "You classify one survey document at a time and return exactly one JSON "
    "object that matches the given schema. You never propose a filename."
)

FILE_CONTEXT_PLACEHOLDER = "{{FILE_CONTEXT}}"
PLACEHOLDER_RE = re.compile(r"\{\{[A-Z0-9_]+\}\}")

# The marker returned when the model never produced anything parseable. It
# fails the schema twice over (additionalProperties:false, plus nine missing
# required fields), so it reaches the same schema_validation_failed stop and
# carries the raw text into the audit for diagnosis. It is an honest marker of
# failure, not a fabricated pass.
UNPARSEABLE_KEY = "model_output_unparseable"

RAW_TEXT_RECORD_LIMIT = 4000
ERROR_RECORD_LIMIT = 2000
SENTINEL_RAW_LIMIT = 500


class ModelCallError(RuntimeError):
    """A transport failure that survived the retry cap, or a request that must
    not be retried. This is NOT a verdict about the document."""


class TransientModelError(RuntimeError):
    """One retryable failure: timeout, connection reset, 408, 409, 429, 5xx."""


class CallBudgetExceeded(ModelCallError):
    """The run-level ceiling on model calls was reached."""


# --------------------------------------------------------------------------
# duck-typed access to the config and the packet
#
# classifier_config.py and handover.py are owned by other agents. This module
# reads them by attribute only, tolerates alternative names, and never imports
# them at module level, so it stays independently importable and testable.
# --------------------------------------------------------------------------
_MISSING = object()


def _pick(obj: Any, names: Sequence[str], default: Any = None) -> Any:
    """First non-None attribute among ``names`` on ``obj``, else ``default``."""
    if obj is None:
        return default
    for name in names:
        value = getattr(obj, name, _MISSING)
        if value is not _MISSING and value is not None:
            return value
    return default


def _block(config: Any, names: Sequence[str]) -> Any:
    return _pick(config, names, default=None)


def _field(packet: Any, *names: str, default: Any = None) -> Any:
    """Read a packet field.

    ``handover.build_packet`` returns a plain dict; an attribute-style packet
    also works. Reading both shapes here is what keeps this module usable
    against either and testable without the handover module at all.
    """
    if packet is None:
        return default
    if isinstance(packet, dict):
        for name in names:
            if name in packet and packet[name] is not None:
                return packet[name]
        return default
    for name in names:
        value = getattr(packet, name, _MISSING)
        if value is not _MISSING and value is not None:
            return value
    return default


def _try_import_handover() -> Any | None:
    try:
        import handover  # noqa: PLC0415 - deliberately lazy and optional
    except Exception:
        return None
    return handover


# --- usage ----------------------------------------------------------------
@dataclass(frozen=True)
class Usage:
    """Token usage for one call, so a run can be costed.

    ``cache_read_input_tokens`` is the number that proves prompt caching is
    actually working; if it stays zero across a run, the stable prefix is not
    byte-identical.
    """

    input_tokens: int = 0
    output_tokens: int = 0
    cache_read_input_tokens: int = 0
    cache_creation_input_tokens: int = 0

    def __add__(self, other: "Usage") -> "Usage":
        return Usage(
            input_tokens=self.input_tokens + other.input_tokens,
            output_tokens=self.output_tokens + other.output_tokens,
            cache_read_input_tokens=(
                self.cache_read_input_tokens + other.cache_read_input_tokens
            ),
            cache_creation_input_tokens=(
                self.cache_creation_input_tokens + other.cache_creation_input_tokens
            ),
        )

    def as_dict(self) -> dict[str, int]:
        return {
            "input_tokens": self.input_tokens,
            "output_tokens": self.output_tokens,
            "cache_read_input_tokens": self.cache_read_input_tokens,
            "cache_creation_input_tokens": self.cache_creation_input_tokens,
        }

    @classmethod
    def from_response(cls, response: Any) -> "Usage":
        usage = getattr(response, "usage", None)
        if usage is None:
            return cls()

        def _int(name: str) -> int:
            value = getattr(usage, name, None)
            if value is None and isinstance(usage, dict):
                value = usage.get(name)
            try:
                return int(value)
            except (TypeError, ValueError):
                return 0

        return cls(
            input_tokens=_int("input_tokens"),
            output_tokens=_int("output_tokens"),
            cache_read_input_tokens=_int("cache_read_input_tokens"),
            cache_creation_input_tokens=_int("cache_creation_input_tokens"),
        )


@dataclass(frozen=True)
class Attempt:
    """One recorded round trip. Never carries credentials or document bytes."""

    index: int
    kind: str                     # "initial" | "repair"
    ok: bool
    error_kind: str | None        # "transport" | "non_json" | "schema" | None
    error: str | None
    latency_ms: int
    raw_chars: int
    usage: Usage = field(default_factory=Usage)

    def as_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "kind": self.kind,
            "ok": self.ok,
            "error_kind": self.error_kind,
            "error": self.error,
            "latency_ms": self.latency_ms,
            "raw_chars": self.raw_chars,
            "usage": self.usage.as_dict(),
        }


@dataclass(frozen=True)
class AdapterResult:
    """The outcome for one document.

    ``obj`` is the last object the model produced. When ``valid`` is False it is
    an INVALID object (or the unparseable marker) and is returned deliberately,
    so the existing schema_validation_failed -> block_batch path fires.
    """

    obj: dict[str, Any]
    valid: bool
    attempts: tuple[Attempt, ...] = ()
    raw_text: str = ""
    usage: Usage = field(default_factory=Usage)
    errors: tuple[str, ...] = ()

    @property
    def repair_rounds(self) -> int:
        return sum(1 for attempt in self.attempts if attempt.kind == "repair")

    def as_telemetry(self) -> dict[str, Any]:
        return {
            "valid": self.valid,
            "attempts": [a.as_dict() for a in self.attempts],
            "usage": self.usage.as_dict(),
            "errors": list(self.errors),
        }


def unparseable_sentinel(raw: str) -> dict[str, Any]:
    """The honest marker for "nothing parseable was ever produced"."""
    return {UNPARSEABLE_KEY: (raw or "")[:SENTINEL_RAW_LIMIT]}


class CallBudget:
    """One shared, thread-safe ceiling on model calls for a whole run.

    Repair rounds and transient retries decrement it too, which is exactly what
    a per-file page estimate cannot see.
    """

    def __init__(self, limit: int) -> None:
        self._limit = int(limit)
        self._used = 0
        self._lock = threading.Lock()

    @property
    def limit(self) -> int:
        return self._limit

    @property
    def used(self) -> int:
        with self._lock:
            return self._used

    @property
    def remaining(self) -> int:
        with self._lock:
            return max(0, self._limit - self._used)

    def take(self) -> None:
        with self._lock:
            if self._used >= self._limit:
                raise CallBudgetExceeded(
                    f"model call budget exhausted after {self._used} calls "
                    f"(limit {self._limit}); no further calls will be made"
                )
            self._used += 1


# --- exception classification --------------------------------------------
_TRANSIENT_STATUS = frozenset({408, 409, 429})
_TRANSIENT_NAMES = frozenset(
    {"APITimeoutError", "APIConnectionError", "RateLimitError", "TransientModelError"}
)


def _try_import_anthropic() -> Any | None:
    try:
        import anthropic  # noqa: PLC0415 - deliberately lazy
    except Exception:
        return None
    return anthropic


def classify_api_exception(exc: BaseException) -> str:
    """Return "transient" or "fatal" for an SDK exception.

    Most-specific-first. 429 / 5xx / connection / timeout are retryable; every
    other 4xx is not, because retrying a malformed or unauthorised request just
    burns money. An exception this function cannot recognise is treated as
    FATAL: not retrying costs one file, retrying blindly costs a whole run.
    """
    if isinstance(exc, TransientModelError):
        return "transient"
    if isinstance(exc, ModelCallError):
        return "fatal"

    anthropic = _try_import_anthropic()
    if anthropic is not None:
        for name in ("APITimeoutError", "APIConnectionError", "RateLimitError"):
            klass = getattr(anthropic, name, None)
            if klass is not None and isinstance(exc, klass):
                return "transient"
        status_error = getattr(anthropic, "APIStatusError", None)
        if status_error is not None and isinstance(exc, status_error):
            code = getattr(exc, "status_code", None)
            if isinstance(code, int) and (code >= 500 or code in _TRANSIENT_STATUS):
                return "transient"
            return "fatal"

    names = {klass.__name__ for klass in type(exc).__mro__}
    if names & _TRANSIENT_NAMES:
        return "transient"
    code = getattr(exc, "status_code", None)
    if isinstance(code, int):
        if code >= 500 or code in _TRANSIENT_STATUS:
            return "transient"
        return "fatal"
    return "fatal"


def assert_no_sampling_params(request: dict[str, Any]) -> None:
    """Hard guard: a sampling parameter must never reach the API.

    Sending one is an immediate HTTP 400 on every current model, so a slip here
    would turn every live call into a non-retryable failure. Raising before the
    call keeps that from ever being a paid mistake.
    """
    present = [key for key in FORBIDDEN_REQUEST_KEYS if key in request]
    if present:
        raise ModelCallError(
            "sampling parameters are removed on current models and must never "
            f"be sent; found {present} in the built request"
        )


# --- structured-output schema sanitiser -----------------------------------
# The structured-output decoder compiles the schema it is given, and it accepts
# only part of JSON Schema: basic types, enum, const, anyOf, allOf, $ref/$defs
# and additionalProperties:false. Numeric constraints (minimum/maximum),
# string constraints (minLength/pattern) and complex array constraints are
# explicitly NOT supported, and if/then/else/not are not on the supported list
# either. The frozen contract schema uses all of them.
#
# Sending it verbatim risks a 400 on EVERY file of a run - the one failure that
# would make a first live run cost nothing but time. So generation gets a
# sanitized COPY and the frozen schema keeps its real job: validating the answer
# afterwards. That ordering matters. The sanitised schema is a generation hint;
# the frozen schema is the gate. Dropping a rule here cannot weaken the gate,
# because a reply that breaks the dropped rule still fails validation and still
# raises schema_validation_failed -> block_batch.
_SCHEMA_DROP_KEYS = frozenset({
    # metadata the decoder has no use for
    "$schema", "$id", "title", "default", "$comment", "examples",
    # conditional application keywords
    "if", "then", "else", "not", "dependentSchemas", "dependentRequired",
    # numeric constraints
    "minimum", "maximum", "exclusiveMinimum", "exclusiveMaximum", "multipleOf",
    # string constraints
    "minLength", "maxLength", "pattern", "format",
    # array/object constraints
    "minItems", "maxItems", "uniqueItems", "contains", "minContains",
    "maxContains", "minProperties", "maxProperties", "patternProperties",
    "propertyNames",
})

_SCHEMA_SUBSCHEMA_MAPS = ("properties", "$defs", "definitions")
_SCHEMA_SUBSCHEMA_LISTS = ("allOf", "anyOf", "oneOf", "prefixItems")


def sanitize_schema_for_structured_output(node: Any) -> Any:
    """Return a copy of ``node`` using only structured-output-safe keywords.

    Two transformations, both loss-only:

    * unsupported keywords are dropped (see ``_SCHEMA_DROP_KEYS``), and a
      subschema left empty by that is dropped with its parent list;
    * ``type: ["string", "null"]`` unions become ``anyOf`` branches, which are
      supported, or collapse to their ``enum`` when one is present (an enum
      already pins the value set, type included).

    ``additionalProperties: false``, ``required`` and every ``enum`` survive, so
    the shape the model is steered towards is still the contract's shape.
    """
    if isinstance(node, list):
        return [sanitize_schema_for_structured_output(item) for item in node]
    if not isinstance(node, dict):
        return node

    out: dict[str, Any] = {}
    for key, value in node.items():
        if key in _SCHEMA_DROP_KEYS:
            continue
        if key in _SCHEMA_SUBSCHEMA_MAPS and isinstance(value, dict):
            cleaned = {
                name: sanitize_schema_for_structured_output(sub)
                for name, sub in value.items()
            }
            if cleaned:
                out[key] = cleaned
            continue
        if key in _SCHEMA_SUBSCHEMA_LISTS and isinstance(value, list):
            entries = [
                entry
                for entry in (
                    sanitize_schema_for_structured_output(item) for item in value
                )
                if entry not in ({}, None)
            ]
            if entries:
                out[key] = entries
            continue
        if key in ("items", "additionalProperties") and isinstance(value, dict):
            out[key] = sanitize_schema_for_structured_output(value)
            continue
        out[key] = value

    types = out.get("type")
    if isinstance(types, list):
        if "enum" in out:
            # An enum already constrains the value set (including null when the
            # contract lists it), so the union adds nothing the decoder needs.
            out.pop("type")
        else:
            description = out.get("description")
            structural = {
                key: value
                for key, value in out.items()
                if key not in ("type", "description")
            }
            branches: list[dict[str, Any]] = []
            for one in types:
                if one == "null":
                    continue
                branches.append({"type": one, **structural})
            if "null" in types:
                branches.append({"type": "null"})
            rebuilt: dict[str, Any] = {}
            if description is not None:
                rebuilt["description"] = description
            rebuilt["anyOf"] = branches
            out = rebuilt

    return out


@dataclass(frozen=True)
class CallOutcome:
    """The raw result of one round trip, before any parsing."""

    raw: str
    usage: Usage
    stop_reason: str | None
    truncated: bool
    latency_ms: int
    # The response's own content blocks, kept so a repair round can replay the
    # assistant turn UNCHANGED. Rebuilding that turn from the text alone drops
    # the thinking blocks, and the guidance for adaptive-thinking models is to
    # echo assistant content back as it came. None means the caller has nothing
    # better than ``raw`` (a stand-in client in a test, say) and the string is
    # replayed instead.
    content: Any = None


class ModelAdapter:
    """Build the request, call the model, extract the JSON, retry within caps.

    ``client``, ``sleep`` and ``budget`` are constructor-injected, which is the
    whole reason every branch below can be exercised with zero network and zero
    wall-clock delay.
    """

    def __init__(
        self,
        config: Any,
        contracts: Any,
        client: Any | None = None,
        sleep: Callable[[float], None] = time.sleep,
        budget: CallBudget | None = None,
        prompt_text: str | None = None,
    ) -> None:
        self.config = config
        self.contracts = contracts
        self._client = client
        self._sleep = sleep
        self.budget = budget
        self._prompt_text = prompt_text
        self._reference_blocks: dict[str, str] | None = None
        self._usage_total = Usage()
        self._usage_lock = threading.Lock()

    # ---- config views ----------------------------------------------------
    @property
    def _model_cfg(self) -> Any:
        return _block(self.config, ("model",))

    @property
    def _retry_cfg(self) -> Any:
        return _block(self.config, ("retry",))

    @property
    def model_id(self) -> str:
        return str(_pick(self._model_cfg, ("model_id", "id"), DEFAULT_MODEL_ID))

    @property
    def max_output_tokens(self) -> int:
        return int(
            _pick(
                self._model_cfg,
                ("max_output_tokens", "max_tokens"),
                DEFAULT_MAX_OUTPUT_TOKENS,
            )
        )

    @property
    def effort(self) -> str | None:
        value = _pick(self._model_cfg, ("effort",), DEFAULT_EFFORT)
        if value in (None, "", "none", "off"):
            return None
        return str(value)

    @property
    def thinking_enabled(self) -> bool:
        value = _pick(self._model_cfg, ("thinking", "thinking_enabled"), True)
        if isinstance(value, str):
            return value.strip().lower() not in ("off", "disabled", "false", "no", "")
        return bool(value)

    @property
    def structured_outputs(self) -> bool:
        return bool(_pick(self._model_cfg, ("structured_outputs",), True))

    @property
    def prompt_caching(self) -> bool:
        """Caching of the stable schema + taxonomy prefix.

        The frozen config carries this as ``cache.enabled``; a model-level
        override is honoured first for callers that set one.
        """
        value = _pick(self._model_cfg, ("prompt_caching", "cache_prompt"), None)
        if value is None:
            value = _pick(_block(self.config, ("cache",)), ("enabled",), None)
        return True if value is None else bool(value)

    @property
    def timeout_seconds(self) -> float:
        return float(
            _pick(self._model_cfg, ("timeout_seconds",), DEFAULT_TIMEOUT_SECONDS)
        )

    @property
    def api_key_env(self) -> str:
        return str(_pick(self._model_cfg, ("api_key_env",), DEFAULT_API_KEY_ENV))

    @property
    def prompt_version(self) -> str:
        return str(_pick(self.config, ("prompt_version",), "unversioned"))

    @property
    def repair_attempts(self) -> int:
        """EXTRA rounds after the first. ``repair_attempts + 1`` calls at worst."""
        return max(0, int(_pick(self._retry_cfg, ("repair_attempts",), DEFAULT_REPAIR_ATTEMPTS)))

    @property
    def transient_total_calls(self) -> int:
        """TOTAL attempts for one transport-failing call, first included.

        The frozen config counts ``transient_attempts`` as EXTRA retries and
        exposes the total as ``transient_total_calls``; that accessor is
        preferred when present so the two never disagree about whether the first
        call is included.
        """
        total = _pick(self._retry_cfg, ("transient_total_calls",), None)
        if total is None:
            total = _pick(
                self._retry_cfg, ("transient_attempts",), DEFAULT_TRANSIENT_ATTEMPTS
            )
        return max(1, int(total))

    @property
    def backoff_initial(self) -> float:
        return float(
            _pick(
                self._retry_cfg,
                ("backoff_initial_seconds", "backoff_seconds"),
                DEFAULT_BACKOFF_INITIAL,
            )
        )

    @property
    def backoff_multiplier(self) -> float:
        return float(
            _pick(self._retry_cfg, ("backoff_multiplier",), DEFAULT_BACKOFF_MULTIPLIER)
        )

    @property
    def backoff_max(self) -> float:
        return float(_pick(self._retry_cfg, ("backoff_max_seconds",), DEFAULT_BACKOFF_MAX))

    @property
    def backoff_jitter(self) -> float:
        return float(_pick(self._retry_cfg, ("backoff_jitter",), DEFAULT_BACKOFF_JITTER))

    # ---- prompt ----------------------------------------------------------
    @property
    def prompt_text(self) -> str:
        """The fixed prompt text, injected or read from ``config.prompt_path``."""
        if self._prompt_text is not None:
            return self._prompt_text
        path = _pick(self.config, ("prompt_path",))
        if path is None:
            raise ModelCallError(
                "no prompt text was supplied and the config carries no prompt_path; "
                "refusing to call the model with an empty prompt"
            )
        try:
            self._prompt_text = Path(path).read_text(encoding="utf-8")
        except OSError as exc:
            raise ModelCallError(f"prompt file could not be read: {exc}") from exc
        return self._prompt_text

    # ---- injected reference blocks --------------------------------------
    def build_reference_blocks(self) -> dict[str, str]:
        """Render the frozen contracts as prompt blocks.

        Everything is rendered from ``contracts.raw[...]`` in FILE ORDER, never
        from a ``frozenset``: set iteration order over strings varies with
        PYTHONHASHSEED between processes, which would make two identical runs
        send two different prompts and break both the prompt cache and the
        recorded prompt hash.

        ``filename_prefix`` is deliberately NOT injected. The model never
        composes a name, and showing it "Q-" or "ISIC-R#-" is what tempts a
        prefix into the descriptor, where it would be duplicated by the
        deterministic assembler.
        """
        if self._reference_blocks is not None:
            return self._reference_blocks

        raw = getattr(self.contracts, "raw", {}) or {}
        blocks = {
            "TAXONOMY": self._render_taxonomy(raw.get("document_taxonomy", {})),
            "DESTINATIONS": self._render_destinations(raw.get("document_taxonomy", {})),
            "LANGUAGES": self._render_languages(raw.get("languages", {})),
            "CLASSIFICATION_VERSIONS": self._render_classification_versions(
                raw.get("classification_versions", {})
            ),
            "READABILITY_STATUSES": self._render_readability_statuses(
                raw.get("readability_statuses", {})
            ),
            "BLOCKING_FLAGS": self._render_blocking_flags(
                raw.get("ai_classifier_schema", {}), raw.get("blocking_conditions", {})
            ),
            "OUTPUT_SCHEMA": json.dumps(
                raw.get("ai_classifier_schema", {}), sort_keys=True, indent=2
            ),
        }
        self._reference_blocks = blocks
        return blocks

    @staticmethod
    def _clean(value: Any) -> str:
        return " ".join(str(value).split())

    def _render_taxonomy(self, taxonomy: dict[str, Any]) -> str:
        lines: list[str] = []
        field_map = {
            "questionnaire": ("questionnaire", "not_applicable", "not_applicable", "not_applicable"),
            "data_layout": ("data_layout", "not_applicable", "not_applicable", "not_applicable"),
            "questionnaire_support": ("questionnaire_support", "not_applicable", "not_applicable", "not_applicable"),
            "annual_report": ("report", "annual", "not_applicable", "not_applicable"),
            "quarterly_report": ("report", "quarterly", "not_applicable", "not_applicable"),
            "monthly_report": ("report", "monthly", "not_applicable", "not_applicable"),
            "methodology": ("methodology_note", "not_applicable", "not_applicable", "not_applicable"),
            "sampling": ("sampling_note", "not_applicable", "not_applicable", "not_applicable"),
            "manual": ("manual", "not_applicable", "not_applicable", "not_applicable"),
            "codebook": ("codebook", "not_applicable", "not_applicable", "not_applicable"),
            "industry_classification_isic": ("classification_code_list", "not_applicable", "industry", "isic"),
            "industry_classification_other": ("classification_code_list", "not_applicable", "industry", "other"),
            "occupation_classification_isco": ("classification_code_list", "not_applicable", "occupation", "isco"),
            "occupation_classification_other": ("classification_code_list", "not_applicable", "occupation", "other"),
            "subnational_classification": ("classification_code_list", "not_applicable", "subnational_geography", "national"),
            "other": ("other", "not_applicable", "not_applicable", "not_applicable"),
        }
        entries = list(taxonomy.get("types", []) or []) + list(
            taxonomy.get("escape_hatches", []) or []
        )
        for entry in entries:
            code = entry.get("type_code")
            if code not in field_map:
                continue
            genre, frequency, domain, standard = field_map[code]
            lines.append(f"- document_genre: {genre}")
            lines.append(f"  reporting_frequency: {frequency}")
            lines.append(f"  classification_domain: {domain}")
            lines.append(f"  classification_standard: {standard}")
            options = entry.get("destination_options")
            if options:
                chooser = entry.get("destination_chosen_by", "ai")
                fallback = entry.get("destination")
                lines.append(
                    f"  destination: choose one of {list(options)} "
                    f"(chosen by {chooser}; fallback {fallback} only when the "
                    "choice is unclear)"
                )
                note = entry.get("destination_note")
                if note:
                    lines.append(f"  destination_note: {self._clean(note)}")
            elif entry.get("destination"):
                lines.append(f"  destination: {entry['destination']}")
            else:
                lines.append("  destination: null (this type is never filed automatically)")
            for key in (
                "definition",
                "include_when",
                "exclude_when",
                "default_when",
            ):
                if entry.get(key):
                    lines.append(f"  {key}: {self._clean(entry[key])}")
            if entry.get("aliases"):
                lines.append(f"  aliases: {', '.join(str(a) for a in entry['aliases'])}")
            if entry.get("match_extensions"):
                lines.append(
                    "  match_extensions: "
                    + ", ".join(str(e) for e in entry["match_extensions"])
                )
        return "\n".join(lines)

    def _render_destinations(self, taxonomy: dict[str, Any]) -> str:
        destinations = getattr(self.contracts, "destinations", None)
        values: Sequence[str]
        if callable(destinations):
            values = destinations()
        else:
            values = tuple(taxonomy.get("destinations", []) or ())
        return "\n".join(f"- {value}" for value in values)

    def _render_languages(self, languages: dict[str, Any]) -> str:
        lines = []
        for entry in languages.get("languages", []) or []:
            lines.append(f"- {entry.get('code')}: {entry.get('name')}")
        return "\n".join(lines)

    def _render_classification_versions(self, versions: dict[str, Any]) -> str:
        lines = []
        for revision in (versions.get("isic", {}) or {}).get("revisions", []) or []:
            lines.append(
                f"- ISIC {revision.get('revision')} -> classification_version "
                f"{revision.get('token')!r}"
            )
        for version in (versions.get("isco", {}) or {}).get("versions", []) or []:
            lines.append(
                f"- {version.get('version')} -> classification_version "
                f"{version.get('token')!r}"
            )
        return "\n".join(lines)

    def _render_readability_statuses(self, statuses: dict[str, Any]) -> str:
        lines = []
        for entry in statuses.get("statuses", []) or []:
            lines.append(f"- {entry.get('code')}: {self._clean(entry.get('meaning', ''))}")
        return "\n".join(lines)

    def _render_blocking_flags(
        self, schema: dict[str, Any], conditions: dict[str, Any]
    ) -> str:
        """Only the codes the SCHEMA lets the model raise, in schema order.

        Reading the permitted set out of the schema rather than hard-coding it
        means a contract change cannot leave the prompt offering the model a
        code the schema will reject. Batch-level and code-detected codes
        (duplicate names, existing target, schema failure, the year check) are
        withheld on purpose: the model must not think it can raise them.
        """
        try:
            allowed = list(
                schema["properties"]["blocking_flags"]["items"]["properties"]["code"]["enum"]
            )
        except (KeyError, TypeError):
            allowed = []
        when_by_code = {
            entry.get("code"): entry.get("when", "")
            for entry in (conditions.get("conditions", []) or [])
        }
        lines = []
        for code in allowed:
            when = self._clean(when_by_code.get(code, ""))
            lines.append(f"- {code}: {when}" if when else f"- {code}")
        return "\n".join(lines)

    # ---- file context ----------------------------------------------------
    def build_file_context(self, packet: Any) -> str:
        """The "you were shown exactly this" statement, per document.

        The evidence rule in the prompt depends on this block: a model may only
        cite what it was actually given, and this is where it learns which
        pages that was.

        The field list is an ALLOW LIST, not a filter. ``folder_year``,
        ``file_path``, ``file_hash`` and ``digest`` are carried in the packet for
        the audit and the cache key, and none of them is shown to the model.
        Withholding ``folder_year`` is what makes the year check work at all: the
        model must report the year the DOCUMENT states about itself, and it
        cannot copy a folder year it was never shown.
        """
        context = {
            # the six echo fields
            "current_file_name": _field(packet, "current_file_name"),
            "extension": _field(packet, "extension"),
            "readability_status": _field(packet, "readability_status"),
            "survey_identifier": _field(packet, "survey_identifier"),
            "survey_identifier_determined": _field(
                packet, "survey_identifier_determined", default=False
            ),
            "source_context": _field(packet, "source_context", "folder_context"),
            # what you were actually shown
            "handover_mode": _field(packet, "handover_mode", "payload_kind"),
            "total_pages": _field(packet, "total_pages"),
            "page_selection": list(_field(packet, "page_selection", default=()) or ()),
            "notes": list(_field(packet, "notes", default=()) or ()),
        }
        return json.dumps(context, indent=2, sort_keys=True, default=str)

    # ---- prompt rendering -----------------------------------------------
    def render_prompt(self, packet: Any) -> tuple[str, str]:
        """Return ``(stable_text, per_document_text)``.

        The split is what makes prompt caching real. Everything before the
        ``{{FILE_CONTEXT}}`` marker is identical for every document in a run, so
        it can carry the cache breakpoint; everything from the marker onwards
        varies per file and is sent after it.
        """
        text = self.prompt_text
        blocks = self.build_reference_blocks()
        for name, value in blocks.items():
            text = text.replace("{{" + name + "}}", value)

        file_context = self.build_file_context(packet)
        if FILE_CONTEXT_PLACEHOLDER in text:
            head, _, tail = text.partition(FILE_CONTEXT_PLACEHOLDER)
            stable = head
            per_document = file_context + tail
        else:
            stable = text
            per_document = file_context

        leftover = PLACEHOLDER_RE.findall(stable) + PLACEHOLDER_RE.findall(per_document)
        if leftover:
            # Never send a half-rendered prompt: it would be a paid call whose
            # instructions are literally incomplete.
            raise ModelCallError(
                f"prompt still contains unrendered placeholders: {sorted(set(leftover))}"
            )
        return stable, per_document

    def render_repair_message(self, errors: Sequence[str]) -> str:
        """One plain user turn listing every problem so far, oldest first.

        It adds no new instruction and never suggests a value: the model is
        told what failed, not what to answer.
        """
        numbered = "\n".join(f"{i}. {error}" for i, error in enumerate(errors, start=1))
        return (
            "Your previous reply did not validate. Fix exactly these problems and "
            "return the corrected JSON object only:\n" + numbered
        )

    # ---- request building ------------------------------------------------
    def build_document_blocks(self, packet: Any) -> list[dict[str, Any]]:
        """The document itself, in packet order.

        A PDF goes as a native document block: the model reads the PDF, scans
        included, so there is no rendering step and no OCR anywhere in this
        pipeline.

        ``handover.build_packet`` returns a dict and owns the block shape, so
        its own ``to_content_blocks`` is used for a dict packet; that keeps the
        two from ever drifting apart. An attribute-style packet with ``parts``
        is built here.
        """
        if isinstance(packet, dict):
            return self._blocks_from_packet_dict(packet)

        blocks: list[dict[str, Any]] = []
        for part in getattr(packet, "parts", ()) or ():
            kind = getattr(part, "kind", None)
            if kind == "pdf":
                blocks.append(
                    {
                        "type": "document",
                        "source": {
                            "type": "base64",
                            "media_type": getattr(part, "media_type", "application/pdf"),
                            "data": _b64(getattr(part, "data", b"")),
                        },
                    }
                )
            elif kind == "image":
                blocks.append(
                    {
                        "type": "image",
                        "source": {
                            "type": "base64",
                            "media_type": getattr(part, "media_type", "image/png"),
                            "data": _b64(getattr(part, "data", b"")),
                        },
                    }
                )
            elif kind == "text":
                label = getattr(part, "label", "") or ""
                body = getattr(part, "text", "") or ""
                blocks.append({"type": "text", "text": f"{label}\n{body}".strip()})
            else:
                raise ModelCallError(f"unknown document part kind: {kind!r}")
        if not blocks:
            raise ModelCallError(
                "packet carries no document content; refusing to call the model "
                f"about {_field(packet, 'current_file_name')!r} with nothing attached"
            )
        return blocks

    def _blocks_from_packet_dict(self, packet: dict[str, Any]) -> list[dict[str, Any]]:
        handover = _try_import_handover()
        blocks: list[dict[str, Any]] | None = None
        if handover is not None and hasattr(handover, "to_content_blocks"):
            blocks = list(handover.to_content_blocks(packet))
        else:
            blocks = _blocks_from_dict_fallback(packet)
        if not blocks:
            raise ModelCallError(
                "packet carries no document content; refusing to call the model "
                f"about {packet.get('current_file_name')!r} with nothing attached"
            )
        return blocks

    def build_messages(
        self, packet: Any, history: Sequence[dict[str, Any]] = ()
    ) -> list[dict[str, Any]]:
        """One user turn, in a fixed order, plus any repair history.

        Order: the stable prefix (schema + taxonomy + fixed instructions) FIRST
        and carrying the cache breakpoint, then the document, then the
        per-document file context. Nothing that varies per file appears before
        the breakpoint, which is what keeps the cached prefix byte-identical
        across every document in a run.
        """
        stable, per_document = self.render_prompt(packet)
        stable_block: dict[str, Any] = {"type": "text", "text": stable}
        if self.prompt_caching:
            stable_block["cache_control"] = {"type": "ephemeral"}

        content: list[dict[str, Any]] = [stable_block]
        content.extend(self.build_document_blocks(packet))
        content.append({"type": "text", "text": per_document})

        messages: list[dict[str, Any]] = [{"role": "user", "content": content}]
        messages.extend(dict(turn) for turn in history)
        return messages

    def output_schema(self) -> dict[str, Any]:
        """The FROZEN schema, exactly as the contract states it (the validator's)."""
        raw = getattr(self.contracts, "raw", {}) or {}
        return raw.get("ai_classifier_schema", {})

    def generation_schema(self) -> dict[str, Any]:
        """The schema actually sent in ``output_config.format``.

        A sanitized copy of the frozen schema, because the structured-output
        decoder does not accept every JSON Schema keyword the contract uses.
        The frozen schema is untouched and still validates every answer.
        """
        schema = self.output_schema()
        if not schema:
            return {}
        return sanitize_schema_for_structured_output(schema)

    def build_request(
        self, packet: Any, history: Sequence[dict[str, Any]] = ()
    ) -> dict[str, Any]:
        """The exact kwargs handed to ``client.messages.create``."""
        request: dict[str, Any] = {
            "model": self.model_id,
            "max_tokens": self.max_output_tokens,
            "system": ROLE_SENTENCE,
            "messages": self.build_messages(packet, history),
        }
        if self.thinking_enabled:
            # budget_tokens is removed on current models; adaptive is the only
            # on-mode. Depth is controlled by output_config.effort below.
            request["thinking"] = {"type": "adaptive"}
        else:
            # OMITTING thinking is not the same as turning it off: on Opus 5 an
            # absent thinking key runs ADAPTIVE. Leaving it out would think and
            # bill while the audit recorded "off", so "off" is said explicitly.
            # (The config already refuses off + effort xhigh/max, which 400s.)
            request["thinking"] = {"type": "disabled"}

        output_config: dict[str, Any] = {}
        effort = self.effort
        if effort:
            output_config["effort"] = effort
        if self.structured_outputs:
            schema = self.generation_schema()
            if schema:
                # Structured outputs CONSTRAIN generation towards the contract's
                # shape, using a sanitized copy (the decoder rejects several of
                # the frozen schema's keywords). The frozen schema still
                # validates the answer afterwards; this only removes most of the
                # malformed-JSON risk.
                output_config["format"] = {"type": "json_schema", "schema": schema}
        if output_config:
            request["output_config"] = output_config

        assert_no_sampling_params(request)
        return request

    # ---- client ----------------------------------------------------------
    @property
    def client(self) -> Any:
        if self._client is None:
            self._client = self._build_client()
        return self._client

    def _build_client(self) -> Any:
        # The SDK retries on its own TWICE by default. Left alone it would
        # silently multiply this module's retry loops: 3 transient x 3 SDK x 2
        # repair rounds is 18 billable sends per document, not the 6 the cost
        # banner implies. One retry mechanism, and it is the one in this file.
        sdk_retries = int(_pick(self._model_cfg, ("max_retries_sdk",), 0))
        if sdk_retries != 0:
            raise ModelCallError(
                f"model.max_retries_sdk is {sdk_retries}; it must be 0. This "
                "module's own bounded retry loops are the only retries the cost "
                "estimate accounts for, and SDK-level retries multiply them."
            )
        anthropic = _try_import_anthropic()
        if anthropic is None:
            raise ModelCallError(
                "the anthropic SDK is not installed; live mode cannot run "
                "(pip install anthropic)"
            )
        kwargs: dict[str, Any] = {
            "timeout": self.timeout_seconds,
            "max_retries": 0,
        }
        api_key = os.environ.get(self.api_key_env)
        if api_key:
            # Read by NAME from the environment. The key is never written to a
            # config file, never logged, and never recorded in telemetry.
            kwargs["api_key"] = api_key
        return anthropic.Anthropic(**kwargs)

    # ---- one call --------------------------------------------------------
    def call_once(self, request: dict[str, Any]) -> CallOutcome:
        """Exactly one round trip. Raises TransientModelError or ModelCallError."""
        assert_no_sampling_params(request)
        # Build the client FIRST, then take the budget slot. A client that fails
        # to construct never sent anything, and charging it a slot would make
        # the budget report spend that did not happen.
        client = self.client
        if self.budget is not None:
            self.budget.take()

        started = time.monotonic()
        try:
            response = client.messages.create(**request)
        except Exception as exc:  # noqa: BLE001 - re-raised, classified below
            kind = classify_api_exception(exc)
            if kind == "transient":
                raise TransientModelError(f"{type(exc).__name__}: {exc}") from exc
            if isinstance(exc, ModelCallError):
                raise
            raise ModelCallError(
                f"{type(exc).__name__}: {exc}{_remedy_hint(exc, request)}"
            ) from exc

        latency_ms = int((time.monotonic() - started) * 1000)
        stop_reason = getattr(response, "stop_reason", None)
        if stop_reason == "refusal":
            details = getattr(response, "stop_details", None)
            category = getattr(details, "category", None)
            # A refusal is not a verdict about the document and must never be
            # recorded as one.
            raise ModelCallError(f"model refused the request (category={category!r})")

        usage = Usage.from_response(response)
        with self._usage_lock:
            self._usage_total = self._usage_total + usage

        raw = _response_text(response)
        blocks = getattr(response, "content", None)
        return CallOutcome(
            raw=raw,
            usage=usage,
            stop_reason=stop_reason,
            truncated=(stop_reason == "max_tokens"),
            latency_ms=latency_ms,
            content=list(blocks) if isinstance(blocks, (list, tuple)) and blocks else None,
        )

    def call_with_transient_retry(self, request: dict[str, Any]) -> CallOutcome:
        """The inner loop: retry only transport failures, with jittered backoff.

        Jitter matters: with several workers, an un-jittered backoff makes every
        worker retry the same 429 in lockstep.
        """
        attempts = self.transient_total_calls
        delay = self.backoff_initial
        last: BaseException | None = None
        for index in range(attempts):
            try:
                return self.call_once(request)
            except TransientModelError as exc:
                last = exc
                if index == attempts - 1:
                    break
                self._sleep(self._jittered(delay))
                delay = min(delay * self.backoff_multiplier, self.backoff_max)
        raise ModelCallError(
            f"transport failure after {attempts} attempt(s): {last}"
        )

    def _jittered(self, delay: float) -> float:
        jitter = max(0.0, min(1.0, self.backoff_jitter))
        if jitter == 0.0:
            return delay
        return random.uniform(delay * (1.0 - jitter), delay * (1.0 + jitter))

    # ---- JSON extraction -------------------------------------------------
    @staticmethod
    def extract_json(raw: str) -> dict[str, Any]:
        """Find the object. Never edit it.

        No key renaming, no field injection, no defaults: extraction locates the
        JSON object and nothing else. Anything that repairs CONTENT here would
        be a quiet way of fabricating a passing answer.
        """
        text = (raw or "").strip()
        if not text:
            raise ValueError("model returned no text")

        candidates = [text]

        fenced = re.search(r"```(?:json)?\s*(.*?)```", text, re.DOTALL)
        if fenced:
            candidates.append(fenced.group(1).strip())

        braced = _first_balanced_object(text)
        if braced:
            candidates.append(braced)

        for candidate in candidates:
            try:
                value = json.loads(candidate)
            except (ValueError, TypeError):
                continue
            if isinstance(value, dict):
                return value
            raise ValueError(
                f"model returned a {type(value).__name__}, not a JSON object"
            )
        raise ValueError("no JSON object could be extracted from the model output")

    # ---- the two bounded loops ------------------------------------------
    def classify(self, packet: Any) -> AdapterResult:
        """One document in, one AdapterResult out.

        Two separate caps. The REPAIR loop handles a reply that will not parse
        or will not validate: the model is shown its own bad reply plus the
        validator's own messages, accumulated across rounds. The TRANSIENT loop
        (inside every call) handles timeouts, 429s and 5xxs.

        After the caps are exhausted this returns the LAST INVALID OBJECT. That
        is deliberate: ``classify.py`` then records schema_validation_failed,
        whose contract action is block_batch, and the stop fires through the
        existing machinery with no special-casing. Nothing here ever constructs
        an object that would pass validation.
        """
        repair_errors: list[str] = []
        history: list[dict[str, Any]] = []
        attempts: list[Attempt] = []
        usage_total = Usage()
        last_obj: dict[str, Any] | None = None
        last_raw = ""
        last_content: Any = None

        rounds = max(1, int(_pick(self._retry_cfg, ("repair_total_calls",),
                                  self.repair_attempts + 1)))
        for round_index in range(rounds):
            kind = "initial" if round_index == 0 else "repair"
            if round_index > 0:
                # Replay the assistant turn exactly as it came back when we have
                # the blocks. A turn rebuilt from the text alone loses the
                # thinking blocks, and this model family expects assistant
                # content echoed unchanged when the conversation continues.
                replay = last_content if last_content else (last_raw or "(empty reply)")
                history = history + [
                    {"role": "assistant", "content": replay},
                    {"role": "user", "content": self.render_repair_message(repair_errors)},
                ]
            request = self.build_request(packet, history)
            outcome = self.call_with_transient_retry(request)
            usage_total = usage_total + outcome.usage
            last_raw = outcome.raw
            last_content = outcome.content

            if outcome.truncated:
                message = (
                    "Your previous reply was cut off before it finished "
                    "(stop_reason=max_tokens). Return the complete JSON object."
                )
                repair_errors.append(message)
                attempts.append(
                    self._attempt(len(attempts) + 1, kind, False, "non_json", message, outcome)
                )
                continue

            try:
                obj = self.extract_json(outcome.raw)
            except ValueError as exc:
                message = f"Your previous reply was not valid JSON: {exc}"
                repair_errors.append(message)
                attempts.append(
                    self._attempt(len(attempts) + 1, kind, False, "non_json", message, outcome)
                )
                continue

            last_obj = obj
            forbidden = {"proposed_file_name", "proposed_filename", "filename"}.intersection(obj)
            if forbidden:
                message = (
                    "model attempted to return a finished filename: "
                    + ", ".join(sorted(forbidden))
                )
                repair_errors.append(message)
                attempts.append(
                    self._attempt(len(attempts) + 1, kind, False, "schema", message, outcome)
                )
                continue
            from classify import normalize_response

            obj = normalize_response(obj)
            last_obj = obj
            try:
                self.contracts.validate_classifier_output(obj)
            except ValueError as exc:  # ClassifierValidationError subclasses ValueError
                message = str(exc)
                repair_errors.append(message)
                attempts.append(
                    self._attempt(len(attempts) + 1, kind, False, "schema", message, outcome)
                )
                continue

            attempts.append(self._attempt(len(attempts) + 1, kind, True, None, None, outcome))
            return AdapterResult(
                obj=obj,
                valid=True,
                attempts=tuple(attempts),
                raw_text=outcome.raw[:RAW_TEXT_RECORD_LIMIT],
                usage=usage_total,
                errors=tuple(repair_errors),
            )

        # Caps exhausted. Return the last invalid object, never a patched one.
        obj = last_obj if last_obj is not None else unparseable_sentinel(last_raw)
        return AdapterResult(
            obj=obj,
            valid=False,
            attempts=tuple(attempts),
            raw_text=last_raw[:RAW_TEXT_RECORD_LIMIT],
            usage=usage_total,
            errors=tuple(repair_errors),
        )

    @staticmethod
    def _attempt(
        index: int,
        kind: str,
        ok: bool,
        error_kind: str | None,
        error: str | None,
        outcome: CallOutcome,
    ) -> Attempt:
        return Attempt(
            index=index,
            kind=kind,
            ok=ok,
            error_kind=error_kind,
            error=(error[:ERROR_RECORD_LIMIT] if error else None),
            latency_ms=outcome.latency_ms,
            raw_chars=len(outcome.raw or ""),
            usage=outcome.usage,
        )

    # ---- attribution -----------------------------------------------------
    @property
    def usage_total(self) -> Usage:
        with self._usage_lock:
            return replace(self._usage_total)

    def attribution(self) -> dict[str, Any]:
        """What was sent, for the audit. Never a credential, never a document."""
        return {
            "model_id": self.model_id,
            "prompt_version": self.prompt_version,
            "max_output_tokens": self.max_output_tokens,
            "thinking": "adaptive" if self.thinking_enabled else "off",
            "effort": self.effort,
            "structured_outputs": self.structured_outputs,
            "prompt_caching": self.prompt_caching,
            "sampling_parameters": "none (removed on current models)",
            "repair_attempts": self.repair_attempts,
            "transient_total_calls": self.transient_total_calls,
            "usage": self.usage_total.as_dict(),
        }


# --- small helpers --------------------------------------------------------
def _remedy_hint(exc: BaseException, request: dict[str, Any]) -> str:
    """Turn a non-retryable rejection into an actionable line for the operator.

    A 400 that names the output format is the one failure a first live run could
    plausibly hit on every file: structured-output decoding does not accept
    every JSON Schema keyword. The schema is sanitized before it is sent
    (``sanitize_schema_for_structured_output``), but if something still will not
    compile, saying so in the error beats leaving someone to guess while the run
    aborts. ``model.structured_outputs: false`` is a real config key, so the
    remedy below can actually be carried out.
    """
    text = f"{exc}".lower()
    if "format" in text or "schema" in text or "output_config" in text:
        if "format" in request.get("output_config", {}):
            return (
                " -- the request carried a sanitized copy of the frozen schema as "
                "a structured-output format; if it is still not accepted, rerun "
                "with model.structured_outputs set to false in the classifier "
                "config (the frozen schema still validates every answer "
                "afterwards, so nothing is weakened by turning it off)"
            )
    return ""


def _blocks_from_dict_fallback(packet: dict[str, Any]) -> list[dict[str, Any]]:
    """Block building for a dict packet when handover is not importable.

    Mirrors ``handover.to_content_blocks``; it exists so this module stays
    usable and testable on its own, never as a second source of truth.
    """
    content = packet.get("content") or {}
    kind = packet.get("payload_kind")
    if kind == "document":
        return [
            {
                "type": "document",
                "source": {
                    "type": "base64",
                    "media_type": content.get("media_type", "application/pdf"),
                    "data": content.get("base64", ""),
                },
            }
        ]
    if kind == "text":
        label = content.get("label", "converted text")
        return [{"type": "text", "text": f"[{label}]\n{content.get('text', '')}"}]
    return []


def _b64(data: Any) -> str:
    """Base64 with no newlines, which the API requires."""
    if isinstance(data, str):
        data = data.encode("utf-8")
    if data is None:
        data = b""
    return base64.standard_b64encode(bytes(data)).decode("ascii")


def _response_text(response: Any) -> str:
    content = getattr(response, "content", None) or []
    parts = []
    for block in content:
        if getattr(block, "type", None) == "text":
            parts.append(getattr(block, "text", "") or "")
    return "".join(parts)


def _first_balanced_object(text: str) -> str | None:
    """The first balanced ``{...}`` run, ignoring braces inside strings."""
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        char = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == '"':
                in_string = False
            continue
        if char == '"':
            in_string = True
        elif char == "{":
            depth += 1
        elif char == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return None
