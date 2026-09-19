"""Loader for ``classifier_config.yaml`` — the classifier's run settings.

One job: turn a YAML file (or nothing at all) into a frozen, fully validated
``ClassifierConfig``. Nothing here calls a model, reads an API key, or touches
the network; it only decides what a later call would be allowed to look like.

Three rules shape the whole module:

* **Fixture by default.** With no config file the result is fixture mode, which
  never spends money. Live is opt-in, always from an explicit file.
* **Fail loud.** Unknown keys, wrong types and out-of-range values raise
  ``ConfigError`` naming the exact key. A typo'd ``page_policy:`` must not
  quietly fall back to the default page policy.
* **Live mode proves its own attribution.** Loading a live config checks that
  ``prompt.version`` has a row in ``PROMPT_VERSIONS.md`` and that the sha256 on
  that row matches the prompt file on disk, so the label the audit records
  cannot drift from the text that was actually sent. Fixture mode sends no
  prompt and needs no prompt file.
* **No sampling parameters.** ``temperature`` / ``top_p`` / ``top_k`` /
  ``budget_tokens`` are refused with a specific message. The current Claude
  models reject them with HTTP 400, so the config layer is where that mistake
  should die — not the first paid call of a 50-file run.

Public surface::

    load_classifier_config(path=None) -> ClassifierConfig
    default_config() -> ClassifierConfig
    ConfigError
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml

# Relative paths in a config file resolve against that file's directory; the
# built-in defaults resolve against this module's directory.
MODULE_DIR = Path(__file__).resolve().parent

CONFIG_VERSION = 1

MODES = ("fixture", "live")
THINKING_MODES = ("adaptive", "off")
EFFORT_LEVELS = ("low", "medium", "high", "xhigh", "max")
PAGE_STRATEGIES = ("first_and_last", "all")

# Effort levels at which the API refuses thinking={"type": "disabled"}.
EFFORT_REQUIRING_THINKING = ("xhigh", "max")

# Keys that must never appear, anywhere, with the reason shown to the operator.
FORBIDDEN_KEYS = {
    "temperature": (
        "sampling parameters are rejected with HTTP 400 by the current Claude "
        "models; remove the key (there is no correct value)"
    ),
    "top_p": (
        "sampling parameters are rejected with HTTP 400 by the current Claude "
        "models; remove the key"
    ),
    "top_k": (
        "sampling parameters are rejected with HTTP 400 by the current Claude "
        "models; remove the key"
    ),
    "budget_tokens": (
        "a fixed thinking budget is removed on the current Claude models; use "
        "model.thinking + model.effort instead"
    ),
    "api_key_env": (
        "the classifier reads no API key. It signs in through the World Bank "
        "gateway with the bank's own token (Codes/readiness/wb_auth.py); "
        "remove the key"
    ),
}

# The model routes the loader accepts. The World Bank gateway is the only
# one; any other name is refused before a provider is built.
PROVIDERS = ("wb_gateway",)

# Keys an earlier draft of the design used. They are still rejected, but with a
# hint instead of a bare "unknown key", because they are the mistakes an
# operator working from an old note will actually make.
RENAMED_KEYS = {
    "cost_guard": "cost",
    "handover": "pages",
    "model.model_id": "model.id",
    "model.max_output_tokens": "model.max_tokens",
    "prompt.prompt_version": "prompt.version",
    "prompt.prompt_path": "prompt.path",
    "cost.max_files": "cost.max_files_per_run",
}

# The prompt version table lives next to the prompt file itself.
PROMPT_VERSIONS_FILENAME = "PROMPT_VERSIONS.md"

# ---- defaults (single source of truth; classifier_config.yaml mirrors them) --
DEFAULTS: dict[str, Any] = {
    "version": CONFIG_VERSION,
    "mode": "fixture",
    "fixture.responses_path": "fixtures/responses.json",
    "model.id": "claude-opus-5",
    # Where the classifier sends a request. "wb_gateway" is the World Bank
    # maifactory gateway, which speaks the OpenAI Responses protocol and
    # signs in with the bank's own token. It is the only model route: no
    # personal API key is read anywhere.
    "model.provider": "wb_gateway",
    "model.max_tokens": 16000,
    "model.thinking": "adaptive",
    "model.effort": "medium",
    "model.max_retries_sdk": 0,
    # 600s, not 120s: a non-streaming Opus 5 call with adaptive thinking on a
    # 12-page PDF can legitimately run for minutes, and a timeout is billed in
    # full by the server even though we get nothing back. The SDK's own default
    # is 600s; matching it stops a slow document from costing three generations.
    "model.timeout_seconds": 600.0,
    "model.structured_outputs": True,
    "prompt.version": "p2",
    "prompt.path": "classifier_prompt.txt",
    "pages.max_pages": 12,
    "pages.strategy": "first_and_last",
    "pages.first_n_pages": 5,
    "pages.include_last_page": True,
    "pages.max_attachment_bytes": 20_000_000,
    # pages.whole_document_max_pages has no fixed default: it follows
    # pages.max_pages, which is the behaviour before it became a key of its
    # own. Set it lower than max_pages to send fewer whole documents while
    # keeping the same ceiling. See _build.
    "converter.text_max_chars": 40_000,
    "converter.min_substantive_chars": 40,
    "converter.sheet_max_sheets": 12,
    "converter.sheet_max_rows": 30,
    "converter.sheet_max_cols": 20,
    "retry.repair_attempts": 1,
    "retry.transient_attempts": 2,
    "retry.backoff_seconds": 2.0,
    "concurrency.max_workers": 4,
    "cost.max_files_per_run": 50,
    # cost.max_total_model_calls has no fixed default: it is computed from the
    # other three numbers (files x repair rounds x transient attempts), which is
    # the true worst case a run can reach. See _build.
    "cache.enabled": True,
    "cache.responses_path": None,
}


class ConfigError(RuntimeError):
    """Raised when the classifier config is missing, malformed, or invalid."""


# --------------------------------------------------------------------------
# Typed settings
# --------------------------------------------------------------------------
@dataclass(frozen=True)
class FixtureSettings:
    responses_path: Path  # canned answers; used in fixture mode only


@dataclass(frozen=True)
class ModelSettings:
    id: str                 # exact, pinned model id, used verbatim
    provider: str           # "wb_gateway", the only route (see DEFAULTS note)
    max_tokens: int         # response cap (thinking shares this budget)
    thinking: str           # "adaptive" -> {"type": "adaptive"}; "off" -> disabled
    effort: str             # output_config.effort; higher costs more
    max_retries_sdk: int    # SDK-level retries; 0 because we retry ourselves
    timeout_seconds: float  # per-call wall clock, in seconds
    # Constrain generation to the output schema via output_config.format. The
    # escape hatch exists because a schema the API will not compile is a 400 on
    # EVERY file; turning this off still leaves the frozen schema validating
    # every answer afterwards, which is the real gate.
    structured_outputs: bool = True

    # Spec-compatible alias: some call sites say model_id.
    @property
    def model_id(self) -> str:
        return self.id

    def thinking_enabled(self) -> bool:
        return self.thinking == "adaptive"


@dataclass(frozen=True)
class PromptSettings:
    version: str
    path: Path


@dataclass(frozen=True)
class PageSettings:
    max_pages: int   # hard ceiling on pages sent per document
    strategy: str    # "first_and_last" | "all"
    # At or below this page count the original PDF is sent untouched. Above it,
    # the first ``first_n_pages`` pages are sent, plus the last page when
    # ``include_last_page`` is set. It defaults to max_pages.
    whole_document_max_pages: int
    first_n_pages: int         # leading pages sent when the document is split
    include_last_page: bool    # keep the tail, which carries codebook pages
    max_attachment_bytes: int  # refuse a file larger than this before sending

    def signature(self) -> str:
        """Stable one-line page policy, recorded in the run attribution.

        Every number that changes which pages are sent appears here. A knob
        left out would let two runs with different page policies record the
        same attribution string.
        """
        last = "+last" if self.include_last_page else ""
        return (
            f"{self.strategy};max{self.max_pages}"
            f";first{self.first_n_pages}{last}"
            f";whole{self.whole_document_max_pages}"
            f";bytes{self.max_attachment_bytes}"
        )


@dataclass(frozen=True)
class ConverterSettings:
    """Caps for the small non-PDF text converter in handover.py."""

    text_max_chars: int          # truncate the extracted text above this
    min_substantive_chars: int   # below this the file counts as having no text
    sheet_max_sheets: int        # spreadsheet: sheets summarised
    sheet_max_rows: int          # spreadsheet: rows per sheet
    sheet_max_cols: int          # spreadsheet: columns per row

    def signature(self) -> str:
        return (
            f"chars{self.text_max_chars};min{self.min_substantive_chars}"
            f";sheets{self.sheet_max_sheets}x{self.sheet_max_rows}"
            f"x{self.sheet_max_cols}"
        )


@dataclass(frozen=True)
class RetrySettings:
    repair_attempts: int      # EXTRA calls after the first on invalid JSON/schema
    transient_attempts: int   # EXTRA calls after the first on a transport failure
    backoff_seconds: float    # base backoff between transient retries

    @property
    def transient_total_calls(self) -> int:
        """Total calls a transport failure may cost: the first plus the retries."""
        return self.transient_attempts + 1

    @property
    def repair_total_calls(self) -> int:
        """Total calls a malformed answer may cost: the first plus the repairs."""
        return self.repair_attempts + 1


@dataclass(frozen=True)
class ConcurrencySettings:
    max_workers: int


@dataclass(frozen=True)
class CostSettings:
    max_files_per_run: int  # above this the run is refused, not silently spent
    # The run-level ceiling on BILLABLE SENDS, which is not the same number as
    # the file count: one document can cost several sends across repair rounds
    # and transient retries. response_provider reads this to build the shared
    # CallBudget; without it the only ceiling is the file count, which
    # under-counts the worst case by repair x transient.
    max_total_model_calls: int = 0


@dataclass(frozen=True)
class CacheSettings:
    enabled: bool  # prompt caching on the stable schema + taxonomy prefix
    # Optional on-disk cache of model ANSWERS, keyed by file hash + model +
    # prompt version + page policy. Separate from ``enabled`` on purpose: those
    # are two unrelated caches, and turning prompt caching off to force fresh
    # answers must not also make every file re-pay the uncached prefix.
    # None (the default) means no answer cache is read or written.
    responses_path: Path | None = None


@dataclass(frozen=True)
class ClassifierConfig:
    version: int
    mode: str
    config_path: Path | None   # None when built from the defaults
    config_sha256: str | None  # sha256 of the config file, for attribution
    fixture: FixtureSettings
    model: ModelSettings
    prompt: PromptSettings
    pages: PageSettings
    converter: ConverterSettings
    retry: RetrySettings
    concurrency: ConcurrencySettings
    cost: CostSettings
    cache: CacheSettings

    # ---- convenience accessors ----------------------------------------
    @property
    def is_live(self) -> bool:
        return self.mode == "live"

    @property
    def responses_path(self) -> Path:
        return self.fixture.responses_path

    @property
    def max_workers(self) -> int:
        return self.concurrency.max_workers

    @property
    def prompt_version(self) -> str:
        return self.prompt.version

    @property
    def prompt_path(self) -> Path:
        return self.prompt.path

    def attribution(self) -> dict[str, Any]:
        """The reproducibility record for one run: what was sent, and how."""
        return {
            "mode": self.mode,
            "model_id": self.model.id,
            "thinking": self.model.thinking,
            "effort": self.model.effort,
            "prompt_version": self.prompt.version,
            "page_policy": self.pages.signature(),
            "config_sha256": self.config_sha256,
        }


# --------------------------------------------------------------------------
# Validation helpers
# --------------------------------------------------------------------------
class _Block:
    """One mapping in the config, validated key by key.

    Every getter records the key it read; ``finish()`` then rejects anything
    left over, which is how a typo becomes a loud error instead of a default.
    """

    def __init__(self, raw: Any, prefix: str, source: str) -> None:
        if raw is None:
            raw = {}
        if not isinstance(raw, dict):
            label = prefix.rstrip(".") or "the config"
            raise ConfigError(
                f"{source}: {label} must be a mapping, got {type(raw).__name__}"
            )
        self.raw: dict[Any, Any] = raw
        self.prefix = prefix
        self.source = source
        self.known: set[str] = set()
        self._check_forbidden()

    # -- errors ---------------------------------------------------------
    def _fail(self, key: str, message: str) -> None:
        raise ConfigError(f"{self.source}: {self.prefix}{key} {message}")

    def _check_forbidden(self) -> None:
        for key in self.raw:
            if isinstance(key, str) and key in FORBIDDEN_KEYS:
                raise ConfigError(
                    f"{self.source}: {self.prefix}{key} is not allowed - "
                    f"{FORBIDDEN_KEYS[key]}"
                )

    # -- getters --------------------------------------------------------
    def _get(self, key: str, default: Any) -> tuple[Any, bool]:
        self.known.add(key)
        if key not in self.raw:
            return default, False
        return self.raw[key], True

    def string(self, key: str, default: str, choices: tuple[str, ...] | None = None) -> str:
        value, present = self._get(key, default)
        if not present:
            return default
        if not isinstance(value, str):
            self._fail(key, f"must be a string, got {type(value).__name__}")
        if not value.strip():
            self._fail(key, "must not be empty")
        if value != value.strip():
            self._fail(key, f"must not have leading or trailing whitespace: {value!r}")
        if choices is not None and value not in choices:
            self._fail(key, f"must be one of {list(choices)}, got {value!r}")
        return value

    def integer(self, key: str, default: int, minimum: int, maximum: int) -> int:
        value, present = self._get(key, default)
        if not present:
            return default
        # bool is a subclass of int: "max_workers: true" is a mistake, not a 1.
        if isinstance(value, bool) or not isinstance(value, int):
            self._fail(key, f"must be an integer, got {type(value).__name__}")
        if not (minimum <= value <= maximum):
            self._fail(key, f"must be between {minimum} and {maximum}, got {value}")
        return value

    def number(self, key: str, default: float, minimum: float, maximum: float) -> float:
        value, present = self._get(key, default)
        if not present:
            return default
        if isinstance(value, bool) or not isinstance(value, (int, float)):
            self._fail(key, f"must be a number, got {type(value).__name__}")
        value = float(value)
        if not (minimum < value <= maximum):
            self._fail(key, f"must be > {minimum} and <= {maximum}, got {value}")
        return value

    def boolean(self, key: str, default: bool) -> bool:
        value, present = self._get(key, default)
        if not present:
            return default
        if not isinstance(value, bool):
            self._fail(key, f"must be true or false, got {type(value).__name__}")
        return value

    def optional_path(self, key: str, base_dir: Path) -> Path | None:
        """A path key that may be absent entirely; absent means None, not a default."""
        value, present = self._get(key, None)
        if not present or value is None:
            return None
        if not isinstance(value, str):
            self._fail(key, f"must be a path string, got {type(value).__name__}")
        if not value.strip():
            self._fail(key, "must not be empty (remove the key to disable it)")
        candidate = Path(value.strip()).expanduser()
        if candidate.is_absolute():
            return candidate
        return (base_dir / candidate).resolve()

    def path(self, key: str, default: str, base_dir: Path) -> Path:
        value, present = self._get(key, default)
        if not present:
            value = default
        if not isinstance(value, str):
            self._fail(key, f"must be a path string, got {type(value).__name__}")
        if not value.strip():
            self._fail(key, "must not be empty")
        candidate = Path(value.strip()).expanduser()
        if candidate.is_absolute():
            return candidate
        return (base_dir / candidate).resolve()

    def sub(self, key: str) -> "_Block":
        self.known.add(key)
        return _Block(self.raw.get(key), f"{self.prefix}{key}.", self.source)

    # -- closing --------------------------------------------------------
    def finish(self) -> None:
        unknown = sorted(str(k) for k in self.raw if k not in self.known)
        if not unknown:
            return
        label = self.prefix.rstrip(".") or "top level"
        hints = [
            f"{key} -> {RENAMED_KEYS[self.prefix + key]}"
            for key in unknown
            if self.prefix + key in RENAMED_KEYS
        ]
        hint = f" (renamed: {'; '.join(hints)})" if hints else ""
        raise ConfigError(
            f"{self.source}: unknown key(s) {unknown} in {label}{hint}; "
            f"allowed: {sorted(self.known)}"
        )


# --------------------------------------------------------------------------
# Live-mode prompt attribution
# --------------------------------------------------------------------------
def _sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _recorded_prompt_sha(table_path: Path, label: str) -> str | None:
    """Return the sha256 recorded for ``label`` in PROMPT_VERSIONS.md, or None."""
    for line in table_path.read_text(encoding="utf-8").splitlines():
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = [cell.strip().strip("`") for cell in stripped.strip("|").split("|")]
        if not cells or cells[0] != label:
            continue
        match = re.search(r"\b([0-9a-f]{64})\b", stripped)
        return match.group(1) if match else ""
    return None


def _verify_prompt_attribution(prompt: PromptSettings, source: str) -> None:
    """In live mode, prove the prompt label names the file that will be sent.

    The label goes into the audit. If it can drift from the file on disk, the
    audit can lie about what was sent, so a mismatch stops the run at startup.
    """
    if not prompt.path.is_file():
        raise ConfigError(
            f"{source}: mode 'live' needs the prompt text, but prompt.path does "
            f"not exist: {prompt.path}"
        )
    table_path = prompt.path.parent / PROMPT_VERSIONS_FILENAME
    if not table_path.is_file():
        raise ConfigError(
            f"{source}: mode 'live' needs {PROMPT_VERSIONS_FILENAME} beside the "
            f"prompt, so the audit can name what was sent; not found: {table_path}"
        )
    recorded = _recorded_prompt_sha(table_path, prompt.version)
    if recorded is None:
        raise ConfigError(
            f"{source}: prompt.version {prompt.version!r} has no row in "
            f"{table_path}. Add a row with the label, the date and the sha256 "
            "of the prompt file."
        )
    actual = _sha256_of(prompt.path)
    if recorded != actual:
        raise ConfigError(
            f"{source}: prompt.version {prompt.version!r} records sha256 "
            f"{recorded or '(none)'} but {prompt.path} hashes to {actual}. The "
            "prompt changed without a new label; add a new row instead of "
            "editing the old one."
        )


# --------------------------------------------------------------------------
# Loading
# --------------------------------------------------------------------------
def _build(raw: dict[str, Any], source: str, base_dir: Path,
           config_path: Path | None, config_sha256: str | None) -> ClassifierConfig:
    top = _Block(raw, "", source)

    version = top.integer("version", DEFAULTS["version"], 0, 1_000_000)
    if version != CONFIG_VERSION:
        raise ConfigError(
            f"{source}: version must be {CONFIG_VERSION}, got {version}. This loader "
            "does not know how to read any other config schema."
        )
    mode = top.string("mode", DEFAULTS["mode"], MODES)

    fixture_block = top.sub("fixture")
    fixture = FixtureSettings(
        responses_path=fixture_block.path(
            "responses_path", DEFAULTS["fixture.responses_path"], base_dir
        ),
    )
    fixture_block.finish()

    model_block = top.sub("model")
    model_id = model_block.string("id", DEFAULTS["model.id"])
    provider = model_block.string(
        "provider", DEFAULTS["model.provider"], PROVIDERS
    )
    if model_id.endswith("-latest"):
        raise ConfigError(
            f"{source}: model.id must be a pinned model id, not a floating alias: "
            f"{model_id!r}. A run whose model can change is not reproducible."
        )
    model = ModelSettings(
        id=model_id,
        provider=provider,
        max_tokens=model_block.integer("max_tokens", DEFAULTS["model.max_tokens"], 2000, 128000),
        thinking=model_block.string("thinking", DEFAULTS["model.thinking"], THINKING_MODES),
        effort=model_block.string("effort", DEFAULTS["model.effort"], EFFORT_LEVELS),
        # 0..0, not 0..5: model_adapter refuses to build a client with a
        # non-zero value (SDK retries multiply this module's own bounded retry
        # loops), so the only useful value is 0 and the config layer is where
        # that should be said - not at the first call of a paid run.
        max_retries_sdk=model_block.integer(
            "max_retries_sdk", DEFAULTS["model.max_retries_sdk"], 0, 0
        ),
        timeout_seconds=model_block.number(
            "timeout_seconds", DEFAULTS["model.timeout_seconds"], 0.0, 3600.0
        ),
        structured_outputs=model_block.boolean(
            "structured_outputs", DEFAULTS["model.structured_outputs"]
        ),
    )
    model_block.finish()
    if model.thinking == "off" and model.effort in EFFORT_REQUIRING_THINKING:
        raise ConfigError(
            f"{source}: model.thinking 'off' cannot be combined with model.effort "
            f"{model.effort!r} - the API rejects disabled thinking at "
            f"{list(EFFORT_REQUIRING_THINKING)} with HTTP 400. Lower the effort or "
            "keep thinking adaptive."
        )

    prompt_block = top.sub("prompt")
    prompt = PromptSettings(
        version=prompt_block.string("version", DEFAULTS["prompt.version"]),
        path=prompt_block.path("path", DEFAULTS["prompt.path"], base_dir),
    )
    prompt_block.finish()

    pages_block = top.sub("pages")
    max_pages = pages_block.integer("max_pages", DEFAULTS["pages.max_pages"], 1, 100)
    pages = PageSettings(
        max_pages=max_pages,
        strategy=pages_block.string("strategy", DEFAULTS["pages.strategy"], PAGE_STRATEGIES),
        # The default follows max_pages, which is what the one key meant before
        # the two were split apart. An operator who sets only max_pages keeps
        # exactly the behaviour they had.
        whole_document_max_pages=pages_block.integer(
            "whole_document_max_pages", max_pages, 1, 100
        ),
        first_n_pages=pages_block.integer(
            "first_n_pages", DEFAULTS["pages.first_n_pages"], 1, 100
        ),
        include_last_page=pages_block.boolean(
            "include_last_page", DEFAULTS["pages.include_last_page"]
        ),
        max_attachment_bytes=pages_block.integer(
            "max_attachment_bytes", DEFAULTS["pages.max_attachment_bytes"], 1, 1_000_000_000
        ),
    )
    pages_block.finish()
    if pages.whole_document_max_pages > pages.max_pages:
        raise ConfigError(
            f"{source}: pages.whole_document_max_pages "
            f"({pages.whole_document_max_pages}) must not exceed pages.max_pages "
            f"({pages.max_pages}). max_pages is the hard ceiling, so a larger "
            "whole-document threshold can never be reached."
        )

    converter_block = top.sub("converter")
    converter = ConverterSettings(
        text_max_chars=converter_block.integer(
            "text_max_chars", DEFAULTS["converter.text_max_chars"], 1, 10_000_000
        ),
        min_substantive_chars=converter_block.integer(
            "min_substantive_chars", DEFAULTS["converter.min_substantive_chars"], 0, 100_000
        ),
        sheet_max_sheets=converter_block.integer(
            "sheet_max_sheets", DEFAULTS["converter.sheet_max_sheets"], 1, 1000
        ),
        sheet_max_rows=converter_block.integer(
            "sheet_max_rows", DEFAULTS["converter.sheet_max_rows"], 1, 10_000
        ),
        sheet_max_cols=converter_block.integer(
            "sheet_max_cols", DEFAULTS["converter.sheet_max_cols"], 1, 1000
        ),
    )
    converter_block.finish()

    retry_block = top.sub("retry")
    retry = RetrySettings(
        repair_attempts=retry_block.integer(
            "repair_attempts", DEFAULTS["retry.repair_attempts"], 0, 3
        ),
        transient_attempts=retry_block.integer(
            "transient_attempts", DEFAULTS["retry.transient_attempts"], 0, 5
        ),
        backoff_seconds=retry_block.number(
            "backoff_seconds", DEFAULTS["retry.backoff_seconds"], 0.0, 300.0
        ),
    )
    retry_block.finish()

    concurrency_block = top.sub("concurrency")
    concurrency = ConcurrencySettings(
        max_workers=concurrency_block.integer(
            "max_workers", DEFAULTS["concurrency.max_workers"], 1, 16
        ),
    )
    concurrency_block.finish()

    cost_block = top.sub("cost")
    max_files_per_run = cost_block.integer(
        "max_files_per_run", DEFAULTS["cost.max_files_per_run"], 1, 10000
    )
    # The default ceiling is the honest worst case, not the file count: every
    # file may cost repair_total_calls x transient_total_calls billable sends.
    # With the shipped numbers that is 50 x 2 x 3 = 300. Stating it here is what
    # lets response_provider build a real CallBudget instead of running unbounded.
    default_total_calls = (
        max_files_per_run * retry.repair_total_calls * retry.transient_total_calls
    )
    cost = CostSettings(
        max_files_per_run=max_files_per_run,
        max_total_model_calls=cost_block.integer(
            "max_total_model_calls", default_total_calls, 1, 1_000_000
        ),
    )
    cost_block.finish()

    cache_block = top.sub("cache")
    cache = CacheSettings(
        enabled=cache_block.boolean("enabled", DEFAULTS["cache.enabled"]),
        responses_path=cache_block.optional_path("responses_path", base_dir),
    )
    cache_block.finish()

    top.finish()

    # Live mode only: the prompt label must name the file that will be sent.
    # Fixture mode never sends a prompt, so it needs no prompt file at all.
    if mode == "live":
        _verify_prompt_attribution(prompt, source)

    return ClassifierConfig(
        version=version,
        mode=mode,
        config_path=config_path,
        config_sha256=config_sha256,
        fixture=fixture,
        model=model,
        prompt=prompt,
        pages=pages,
        converter=converter,
        retry=retry,
        concurrency=concurrency,
        cost=cost,
        cache=cache,
    )


def default_config() -> ClassifierConfig:
    """The built-in defaults: fixture mode, no config file needed.

    Paths resolve against this module's directory, so the object works from any
    working directory.
    """
    return _build({}, "<defaults>", MODULE_DIR, None, None)


def load_classifier_config(path: Path | str | None = None) -> ClassifierConfig:
    """Load and validate a classifier config.

    ``path=None`` returns :func:`default_config` (fixture mode), so every
    existing caller keeps working with no config file at all. An explicit path
    that does not exist is a ``ConfigError``: a run must never start against a
    config the operator thinks they supplied and did not.
    """
    if path is None:
        return default_config()

    config_path = Path(path).expanduser()
    if not config_path.exists():
        raise ConfigError(f"Classifier config not found: {config_path}")
    if not config_path.is_file():
        raise ConfigError(f"Classifier config is not a file: {config_path}")

    config_path = config_path.resolve()
    source = str(config_path)

    data = config_path.read_bytes()
    config_sha256 = hashlib.sha256(data).hexdigest()

    try:
        raw = yaml.safe_load(data.decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError) as exc:
        raise ConfigError(f"{source}: not valid UTF-8 YAML: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConfigError(
            f"{source}: the config must be a YAML mapping, got "
            f"{type(raw).__name__} (an empty file is not a config)"
        )

    return _build(raw, source, config_path.parent, config_path, config_sha256)
