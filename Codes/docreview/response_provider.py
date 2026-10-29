"""The provider seam: where the classifier's answer comes from.

``classify.py`` already isolates validation from the source of the answer. It
looks the answer up, validates it against the frozen schema, and shapes a
``ClassifyResult``; everything after the schema check is provider-neutral. This
module is that one line of difference, made explicit:

* :class:`FixtureProvider` serves the canned ``fixtures/responses.json``. This is
  today's behaviour moved behind the interface, including the hard error for a
  readable file with no canned entry.
* :class:`LiveModelProvider` builds the request and calls a real multimodal
  model through :mod:`model_adapter`.

Two safety properties are the reason this file exists as its own seam.

**Live mode can never silently fall through to fixture answers.** That failure
would be invisible (canned answers look fine) and expensive (a run that claims
to have read the documents but did not). :func:`build_provider` dispatches on
mode explicitly and ordered, with no fallback branch, and an unrecognised mode
raises rather than defaulting to anything.

**An unbuildable packet never reaches the model.** A packet with no document
content is a paid call on nothing, and the model's only remaining signal would
be the filename, which is exactly the confident-wrong generator. Such a packet
raises :class:`UnbuildablePacketError` instead.

Nothing here validates the classifier output. The caller does that, with the
frozen validator, exactly as before.
"""
from __future__ import annotations

import hashlib
import json
import threading
import time
import warnings
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Sequence

import vendored

MODE_FIXTURE = "fixture"
MODE_LIVE = "live"
KNOWN_MODES = (MODE_FIXTURE, MODE_LIVE)

DEFAULT_MAX_WORKERS = 4
DEFAULT_CONSECUTIVE_FAILURE_LIMIT = 3


class ProviderError(RuntimeError):
    """The provider seam could not serve an answer."""


class MissingFixtureResponse(ProviderError, KeyError):
    """A readable file with no canned answer in fixture mode.

    Deliberately both: ``KeyError`` because that is what this failure has always
    been and what callers catch, and ``ProviderError`` so the CLI's own
    classifier-error handler turns it into a plain "nothing was written" message
    instead of a raw traceback.
    """


class UnbuildablePacketError(ProviderError):
    """A packet carries no document content, so no model call may be made."""


# --------------------------------------------------------------------------
# packet helpers (duck-typed: handover.ContentPacket is another agent's file)
# --------------------------------------------------------------------------
def packet_field(packet: Any, *names: str, default: Any = None) -> Any:
    """Read a packet field from a dict packet or an attribute-style one.

    ``handover.build_packet`` returns a plain dict; supporting both shapes here
    keeps this seam usable against either and testable without handover.
    """
    if packet is None:
        return default
    if isinstance(packet, dict):
        for name in names:
            if name in packet and packet[name] is not None:
                return packet[name]
        return default
    for name in names:
        value = getattr(packet, name, None)
        if value is not None:
            return value
    return default


def packet_file_name(packet: Any) -> str:
    """The current file name, from a packet, a file record, or a bare string.

    ``name`` is accepted beside ``current_file_name`` so an intake file record
    can be handed to ``misses`` directly, without a packet build.
    """
    if isinstance(packet, str):
        return packet
    name = packet_field(packet, "current_file_name", "name")
    if name:
        return str(name)
    raise ProviderError(f"packet has no current_file_name: {packet!r}")


def packet_readability(packet: Any) -> Any:
    return packet_field(packet, "readability_status")


def packet_is_unbuildable(packet: Any) -> bool:
    """True when this packet carries no document for the model to read.

    ``handover.build_packet`` never raises: on a file it cannot prepare it
    returns a packet marked ``buildable: False`` with ``payload_kind: "none"``,
    and ``handover.minimal_packet`` (the filename-only packet every fixture
    caller gets) is marked the same way. That flag is checked first and is
    authoritative. The content checks behind it catch an attribute-style packet
    that carries no flag.

    A packet like this must never reach a paid call: the model would be billed
    for a document it cannot see, with the filename as its only signal, which is
    the confident-wrong generator this design exists to prevent.
    """
    if packet is None:
        return True

    buildable = packet_field(packet, "buildable", default=None)
    if buildable is not None and not buildable:
        return True

    mode = packet_field(packet, "handover_mode", "payload_kind", default=None)
    if mode in (None, "", "none"):
        return True

    if isinstance(packet, dict):
        return not packet.get("content")
    if not (getattr(packet, "parts", ()) or ()):
        return True
    return False


def packet_unbuildable_reason(packet: Any) -> str:
    reason = packet_field(packet, "unbuildable_reason")
    if reason:
        return str(reason)
    mode = packet_field(packet, "handover_mode", "payload_kind", default=None)
    return f"no document content (payload_kind={mode!r})"


def _mode_of(config: Any) -> str:
    mode = getattr(config, "mode", None)
    if mode is None:
        return MODE_FIXTURE
    return str(mode).strip().lower()


# --------------------------------------------------------------------------
# fixture provider
# --------------------------------------------------------------------------
class FixtureProvider:
    """The canned-answers provider. No network, no packets, no I/O per file."""

    name = "fixture"
    wants_packets = False

    def __init__(self, responses: dict[str, Any], responses_path: Any = None) -> None:
        self._responses = responses
        self._responses_path = str(responses_path) if responses_path else None
        self._served = 0

    @classmethod
    def from_path(cls, path: Path | str) -> "FixtureProvider":
        # vendored.load_json directly, NOT classify.load_responses: classify
        # imports this module, so importing it back at module scope would be a
        # circular import on a partially initialised module.
        return cls(vendored.load_json(Path(path)), responses_path=path)

    def prefetch(self, packets: Sequence[Any]) -> None:  # noqa: ARG002 - interface
        """No-op. A fixture run resolves nothing up front and costs nothing."""
        return None

    def misses(self, packets: Sequence[Any]) -> list[str]:  # noqa: ARG002 - interface
        """Always empty. A fixture answer is free, so no file waits on money."""
        return []

    def get(self, packet: Any) -> dict[str, Any]:
        file_name = packet_file_name(packet)
        response = self._responses.get(file_name)
        if response is None:
            # A readable file with no canned response is a hard error in the
            # fixture harness: fail loud rather than silently skip. This message
            # is the one classify.py used to raise; keep it byte-identical.
            raise MissingFixtureResponse(
                f"No classifier response for readable file {file_name!r} "
                f"(readability_status={packet_readability(packet)})"
            )
        self._served += 1
        return response

    def telemetry(self) -> dict[str, Any]:
        return {
            "provider": self.name,
            "responses_path": self._responses_path,
            "entries": len(self._responses),
            "served": self._served,
            "calls_made": 0,
        }


# --------------------------------------------------------------------------
# live provider
# --------------------------------------------------------------------------
@dataclass
class _CacheEntry:
    obj: dict[str, Any]
    valid: bool
    from_cache: bool = False
    telemetry: dict[str, Any] | None = None


class _Skipped(RuntimeError):
    """Internal: the circuit breaker tripped before this packet was submitted."""


class LiveModelProvider:
    """Builds the request and calls the model, one call per document.

    Packets are never merged: the frozen schema is one object per file.
    """

    name = "live"
    wants_packets = True

    def __init__(
        self,
        config: Any,
        prompt_text: str | None = None,
        contracts: Any = None,
        adapter: Any = None,
        *,
        allow_synchronous_get: bool = False,
        cached_only: bool = False,
        max_model_calls: int | None = None,
    ) -> None:
        self.config = config
        self.prompt_text = prompt_text
        self.contracts = contracts
        self._adapter = adapter
        self._allow_synchronous_get = allow_synchronous_get
        # cached_only means: serve memory and disk, never call. A miss is
        # recorded and reported through ``misses``; the caller turns it into a
        # per-file skip. The flag is public and mutable on purpose: one session
        # provider alternates between cached-only refreshes and one consented
        # live read.
        self.cached_only = bool(cached_only)
        # max_model_calls overrides the config's cost-guard ceiling on the
        # shared CallBudget. 0 is legal and enforces cached-only at the
        # adapter: any surprise send raises CallBudgetExceeded. It must be set
        # before the first call builds the adapter.
        self.max_model_calls = max_model_calls

        self._results: dict[str, _CacheEntry] = {}
        self._lock = threading.Lock()
        self._aborted = threading.Event()
        self._consecutive_failures = 0
        self._errors: list[str] = []
        # One per DOCUMENT, not one per billable send: a document may cost
        # several sends across repair rounds and transient retries. The real
        # send count is in the adapter attempts and the CallBudget.
        self._documents_called = 0
        self._cache_hits = 0
        self._cached_only_misses: set[str] = set()
        self._skipped = 0
        self._wall_ms = 0
        self._disk_cache: dict[str, Any] | None = None
        self._disk_cache_dirty = False

    # ---- adapter ---------------------------------------------------------
    @property
    def adapter(self) -> Any:
        if self._adapter is None:
            import model_adapter  # lazy: fixture runs never touch this

            budget = None
            # The explicit override wins over the config ceiling. 0 builds a
            # budget that refuses the first call, which is the child-side
            # enforcement of a cached-only run.
            limit = (
                int(self.max_model_calls)
                if self.max_model_calls is not None
                else _cost_guard_limit(self.config)
            )
            if limit is not None:
                budget = model_adapter.CallBudget(limit)
            # The World Bank gateway is the only model route. Any other
            # provider name is refused here, before an adapter exists, so
            # no config can open a second route.
            provider = getattr(
                getattr(self.config, "model", None), "provider", "wb_gateway"
            )
            if provider != "wb_gateway":
                raise ProviderError(
                    f"model.provider {provider!r} is not a model route; the "
                    "classifier runs only through the World Bank gateway "
                    "(wb_gateway), so no model call was made."
                )
            import gateway_adapter  # lazy for the same reason

            self._adapter = gateway_adapter.GatewayAdapter(
                self.config,
                self.contracts,
                prompt_text=self.prompt_text,
                budget=budget,
            )
        return self._adapter

    # ---- settings --------------------------------------------------------
    @property
    def max_workers(self) -> int:
        value = getattr(self.config, "max_workers", None)
        if value is None:
            value = getattr(getattr(self.config, "concurrency", None), "max_workers", None)
        try:
            return max(1, int(value))
        except (TypeError, ValueError):
            return DEFAULT_MAX_WORKERS

    @property
    def consecutive_failure_limit(self) -> int:
        value = getattr(self.config, "consecutive_failure_limit", None)
        if value is None:
            value = getattr(
                getattr(self.config, "concurrency", None),
                "consecutive_failure_limit",
                None,
            )
        try:
            return max(1, int(value))
        except (TypeError, ValueError):
            return DEFAULT_CONSECUTIVE_FAILURE_LIMIT

    # ---- prefetch --------------------------------------------------------
    def prefetch(self, packets: Sequence[Any]) -> None:
        """Resolve many packets up front, concurrently, inside the provider.

        The orchestrator's per-file loop stays sequential and simply hits the
        memoized results, so every answer is collected before the blocking
        conditions are evaluated. A schema failure sends its own file to a
        person (route_to_human_review), and the other files go on. CHANGED
        (2026-10-28, stale texts): this said that a single schema failure
        halts the whole batch, which was the contract before 2026-10-27.
        """
        packets = [packet for packet in packets or () if packet is not None]
        if not packets:
            return

        # The guard comes first, before any thread is started: a packet with no
        # document must never buy a paid call.
        for packet in packets:
            if packet_is_unbuildable(packet):
                raise UnbuildablePacketError(
                    "refusing to send a packet with no document content to the "
                    f"model: {packet_file_name(packet)!r} - "
                    f"{packet_unbuildable_reason(packet)}"
                )

        todo = []
        for packet in packets:
            name = packet_file_name(packet)
            if name in self._results:
                continue
            cached = self._read_disk_cache(packet)
            if cached is not None:
                self._results[name] = _CacheEntry(obj=cached, valid=True, from_cache=True)
                self._cache_hits += 1
                continue
            todo.append(packet)
        if not todo:
            return

        if self.cached_only:
            # Serve memory and disk, never call. Each miss is recorded so
            # ``misses`` and the telemetry can report it; the caller turns it
            # into a per-file skip with the "not yet classified" evidence.
            with self._lock:
                for packet in todo:
                    self._cached_only_misses.add(packet_file_name(packet))
            return

        # Build the adapter once, on this thread, so the workers never race to
        # construct it (and so a construction failure happens before any call).
        _ = self.adapter

        started = time.monotonic()
        failures: list[tuple[int, BaseException]] = []
        results: dict[str, _CacheEntry] = {}

        # The FIRST document runs alone, on this thread, before the pool starts.
        # From a cold cache, four concurrent first requests each WRITE the whole
        # stable prefix (schema + taxonomy, ~11k tokens, billed at 1.25x) instead
        # of one writing it and three reading it. One warm-up call turns three
        # cache writes into three cache reads for the rest of the run, and it
        # also surfaces an auth or schema failure before three more are paid for.
        first, rest = todo[0], todo[1:]
        # try/finally, and the finally does the saving. The two handlers below
        # catch Exception, and KeyboardInterrupt is a BaseException, so a
        # person pressing Ctrl-C used to walk straight past the flush and throw
        # away every answer the run had already PAID for. A batch of twenty
        # cost twenty calls and kept none of them, and the next run paid again.
        try:
            try:
                results[packet_file_name(first)] = self._resolve_one(first)
            except _Skipped:
                self._skipped += 1
            except Exception as exc:  # noqa: BLE001 - re-raised below, in order
                failures.append((-1, exc))
            todo = rest

            with ThreadPoolExecutor(max_workers=self.max_workers) as pool:
                futures = {
                    pool.submit(self._resolve_one, packet): (index, packet)
                    for index, packet in enumerate(todo)
                }
                # The pool ALWAYS drains: a worker failure never leaves live
                # calls in flight, and everything already paid for is kept.
                for future, (index, packet) in futures.items():
                    try:
                        entry = future.result()
                    except _Skipped:
                        self._skipped += 1
                        continue
                    except Exception as exc:  # noqa: BLE001 - re-raised below
                        failures.append((index, exc))
                        continue
                    results[packet_file_name(packet)] = entry
        finally:
            # Money already spent is saved before anything else happens, so
            # the answers survive an interrupt, a crash, and a clean run alike.
            self._results.update(results)
            self._wall_ms += int((time.monotonic() - started) * 1000)
            self._flush_disk_cache()

        if failures:
            failures.sort(key=lambda item: item[0])
            for _, exc in failures[1:]:
                self._errors.append(f"{type(exc).__name__}: {exc}")
            raise failures[0][1]

    def _resolve_one(self, packet: Any) -> _CacheEntry:
        if self._aborted.is_set():
            # The circuit breaker tripped. Without this, a global outage makes
            # every remaining file pay its full retry budget before failing.
            raise _Skipped(packet_file_name(packet))

        import model_adapter  # lazy

        adapter = self._adapter if self._adapter is not None else self.adapter
        try:
            result = adapter.classify(packet)
        except model_adapter.ModelCallError:
            with self._lock:
                self._documents_called += 1
                self._consecutive_failures += 1
                if self._consecutive_failures >= self.consecutive_failure_limit:
                    self._aborted.set()
            raise

        with self._lock:
            self._documents_called += 1
            self._consecutive_failures = 0

        entry = _CacheEntry(
            obj=result.obj,
            valid=bool(result.valid),
            telemetry=result.as_telemetry() if hasattr(result, "as_telemetry") else None,
        )
        if entry.valid:
            # Invalid objects are never cached to disk: a schema failure must
            # stay reproducible on a re-run.
            self._write_disk_cache(packet, entry.obj)
        return entry

    # ---- get -------------------------------------------------------------
    def get(self, packet: Any) -> dict[str, Any]:
        """The RAW classifier-output object for one packet.

        The object is returned unvalidated, including when the adapter's repair
        cap was exhausted and it is invalid. That is the point: the caller's
        schema gate then raises schema_validation_failed, whose contract action
        is route_to_human_review, so the file waits for a person. A provider
        that quietly produced a passing object instead would file a document
        that no check passed.
        """
        if packet_is_unbuildable(packet):
            raise UnbuildablePacketError(
                "refusing to send a packet with no document content to the model: "
                f"{packet_file_name(packet)!r} - "
                f"{packet_unbuildable_reason(packet)}"
            )
        name = packet_file_name(packet)
        entry = self._results.get(name)
        if entry is not None:
            return entry.obj
        if not self._allow_synchronous_get:
            # A miss means the caller is asking about a file it never prefetched.
            # Failing loudly is the only safe answer: the alternative is an
            # uncounted paid call that no cost estimate ever saw.
            raise ProviderError(
                f"no classifier result for {name!r}; prefetch() was not run for "
                "this packet (set allow_synchronous_get=True to call on demand)"
            )
        self.prefetch([packet])
        entry = self._results.get(name)
        if entry is None:
            raise ProviderError(f"the model produced no result for {name!r}")
        return entry.obj

    def is_valid(self, packet: Any) -> bool | None:
        entry = self._results.get(packet_file_name(packet))
        return None if entry is None else entry.valid

    # ---- misses ----------------------------------------------------------
    def misses(self, packets: Sequence[Any]) -> list[str]:
        """The files in ``packets`` that a fresh billable call would classify.

        This is the ONE counting authority for unclassified model-bound
        files: both the pre-count gates and the cached-only skip path read
        it. Memory and the disk cache are both consulted, so a file whose
        answer any earlier run paid for is never counted as a miss.

        ``packets`` accepts content packets, intake file records (``name`` +
        ``sha256``), or bare file names. A bare name cannot be checked
        against the disk cache (no content hash), so it counts as a miss
        unless it is already in memory. Order is preserved; names are unique.
        """
        out: list[str] = []
        for item in packets or ():
            if item is None:
                continue
            name = packet_file_name(item)
            if name in out:
                continue
            if name in self._results:
                continue
            if not isinstance(item, str) and self._read_disk_cache(item) is not None:
                continue
            out.append(name)
        return out

    # ---- disk cache ------------------------------------------------------
    def _cache_path(self) -> Path | None:
        """Where model ANSWERS are cached on disk, or None when off.

        Deliberately NOT gated on ``cache.enabled``: that switch is the API-side
        prompt cache on the stable prefix, an unrelated thing. Tying the two
        together meant that turning prompt caching off to force fresh answers
        also made every file re-pay the uncached prefix. The answer cache is on
        exactly when a path is configured.
        """
        cache = getattr(self.config, "cache", None)
        if cache is None:
            return None
        path = getattr(cache, "responses_path", None) or getattr(cache, "path", None)
        return Path(path) if path else None

    def _cache_key(self, packet: Any) -> str | None:
        # ``sha256`` is the same content hash under the intake record's name,
        # so ``misses`` can consult the disk cache without a packet build.
        file_hash = packet_field(packet, "file_hash", "sha256")
        if not file_hash:
            # No content hash means no safe key: a cached answer could be served
            # for a different file. Skip the cache rather than risk that.
            return None
        pages = getattr(self.config, "pages", None)
        signature = ""
        if pages is not None and hasattr(pages, "signature"):
            try:
                signature = str(pages.signature())
            except Exception:  # noqa: BLE001 - a signature is optional
                signature = ""
        model_id = str(
            getattr(getattr(self.config, "model", None), "model_id", None)
            or getattr(getattr(self.config, "model", None), "id", None)
            or ""
        )
        prompt_version = str(getattr(self.config, "prompt_version", "") or "")
        raw = (f"{file_hash}|{model_id}|{prompt_version}|{signature}"
               f"|{self._contracts_fingerprint()}")
        return hashlib.sha256(raw.encode("utf-8")).hexdigest()

    def _contracts_fingerprint(self) -> str:
        """A fingerprint of the frozen contracts, because they are part of
        the question the model is asked.

        The taxonomy, the destinations, the languages, the blocking codes
        and the output schema are rendered into the prompt at call time
        (model_adapter.build_reference_blocks). ``prompt_version`` is
        pinned to classifier_prompt.txt alone, so it does not move when a
        contract does. Without this term, adding a document type to
        document_taxonomy.yaml and re-running serves every document the
        answer it gave under the OLD taxonomy, and the audit then stamps
        the new taxonomy version on it.

        A contracts change re-asks every document once. That is the point:
        the rulebook changed, so the old answers are answers to a
        different question.
        """
        raw = getattr(self.contracts, "raw", None)
        if not raw:
            return ""
        try:
            text = json.dumps(raw, sort_keys=True, default=str)
        except (TypeError, ValueError):
            # A contract that will not serialise must not silence the key.
            # Falling back to "" would quietly restore the stale-answer bug,
            # so vary the key instead and re-ask.
            return "unserialisable"
        return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]

    def _load_disk_cache(self) -> dict[str, Any]:
        if self._disk_cache is not None:
            return self._disk_cache
        path = self._cache_path()
        self._disk_cache = {}
        if path is None or not path.exists():
            return self._disk_cache
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
            if isinstance(value, dict):
                self._disk_cache = value
        except (OSError, ValueError) as exc:
            # A cache is an optimisation, never a source of truth.
            warnings.warn(f"model response cache unreadable, ignoring: {exc}", stacklevel=2)
        return self._disk_cache

    def _read_disk_cache(self, packet: Any) -> dict[str, Any] | None:
        if self._cache_path() is None:
            return None
        key = self._cache_key(packet)
        if key is None:
            return None
        entry = self._load_disk_cache().get(key)
        if isinstance(entry, dict) and isinstance(entry.get("obj"), dict):
            return entry["obj"]
        return None

    def _write_disk_cache(self, packet: Any, obj: dict[str, Any]) -> None:
        if self._cache_path() is None:
            return
        key = self._cache_key(packet)
        if key is None:
            return
        model = getattr(self.config, "model", None)
        with self._lock:
            self._load_disk_cache()[key] = {
                "file_name": packet_file_name(packet),
                "obj": obj,
                "model_id": getattr(model, "model_id", None) or getattr(model, "id", None),
                "prompt_version": getattr(self.config, "prompt_version", None),
                "written_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            }
            self._disk_cache_dirty = True
            # Every valid answer reaches disk the moment it exists. The batch
            # flush in prefetch stays as a backstop, but a paid answer must
            # survive a hard kill between now and then.
            self._flush_disk_cache()

    def _flush_disk_cache(self) -> None:
        path = self._cache_path()
        if path is None or not self._disk_cache_dirty:
            return
        try:
            vendored.atomic_json(path, self._load_disk_cache())
            self._disk_cache_dirty = False
        except OSError as exc:
            warnings.warn(f"model response cache could not be written: {exc}", stacklevel=2)

    # ---- telemetry -------------------------------------------------------
    def _billed_calls(self) -> int | None:
        """Sends actually made, from the shared call budget, when there is one."""
        budget = getattr(self._adapter, "budget", None)
        used = getattr(budget, "used", None)
        return int(used) if isinstance(used, int) else None

    def telemetry(self) -> dict[str, Any]:
        """Per-run attribution and attempt log. No credentials, no document bytes."""
        attribution: dict[str, Any] = {}
        if self._adapter is not None and hasattr(self._adapter, "attribution"):
            try:
                attribution = self._adapter.attribution()
            except Exception:  # noqa: BLE001 - telemetry must never break a run
                attribution = {}
        return {
            "provider": self.name,
            "files": len(self._results),
            "documents_called": self._documents_called,
            "model_calls_billed": self._billed_calls(),
            "cache_hits": self._cache_hits,
            "cached_only": self.cached_only,
            "cached_only_misses": sorted(self._cached_only_misses),
            "skipped_after_breaker": self._skipped,
            "invalid_files": sorted(
                name for name, entry in self._results.items() if not entry.valid
            ),
            "attempts_by_file": {
                name: entry.telemetry
                for name, entry in self._results.items()
                if entry.telemetry is not None
            },
            "wall_ms": self._wall_ms,
            "errors": list(self._errors),
            "attribution": attribution,
        }


def _cost_guard_limit(config: Any) -> int | None:
    """The run-level ceiling on model calls, when the config carries one.

    The block is named cost_guard in the spec and cost in the frozen config;
    both are read. None means no shared budget object is built.
    """
    for block_name in ("cost_guard", "cost"):
        guard = getattr(config, block_name, None)
        limit = getattr(guard, "max_total_model_calls", None)
        if limit is None:
            continue
        try:
            return int(limit)
        except (TypeError, ValueError):
            return None
    return None


# --------------------------------------------------------------------------
# factory + shim
# --------------------------------------------------------------------------
def build_provider(
    config: Any,
    contracts: Any = None,
    responses_path: Path | str | None = None,
    *,
    adapter: Any = None,
    prompt_text: str | None = None,
) -> Any:
    """Return the provider for ``config.mode``.

    The dispatch is explicit and ordered, and there is deliberately NO fallback
    branch. Live mode must never be able to reach the fixture provider: that
    failure would print a live banner and serve canned answers, which is both
    invisible in the outputs and expensive in the belief it creates.

    This is also the only function in the module that constructs a
    network-capable object, so "could this run touch the network" is a
    one-function audit.
    """
    mode = _mode_of(config)

    if mode == MODE_LIVE:
        if contracts is None and adapter is None:
            raise TypeError(
                "build_provider in live mode needs contracts (the frozen schema "
                "and taxonomy are injected into the prompt); got None"
            )
        return LiveModelProvider(
            config,
            prompt_text=prompt_text,
            contracts=contracts,
            adapter=adapter,
        )

    if mode == MODE_FIXTURE:
        path = responses_path or getattr(config, "responses_path", None)
        if path is None:
            raise ProviderError(
                "fixture mode needs a responses path (config.responses_path or "
                "an explicit argument)"
            )
        return FixtureProvider.from_path(path)

    raise ProviderError(
        f"unknown classifier mode {mode!r}; expected one of {list(KNOWN_MODES)}"
    )


def coerce_provider(
    source: Any,
    config: Any = None,
    contracts: Any = None,
    *,
    prompt_text: str | None = None,
) -> Any:
    """Accept whatever the caller has and return a provider.

    The branch order is load-bearing and must not be reshuffled:

    1. LIVE MODE comes FIRST, ahead of every source shape. This is the one
       invariant the module exists to hold: a live run must never be served
       canned answers, whatever the caller happened to pass. A live invocation
       may still carry a ``--responses`` path or a dict of answers; both are
       ignored rather than quietly obeyed. An already-built provider object is
       the single exception, handled below, because that is the test-injection
       seam and a caller holding a provider has chosen it deliberately;
    2. a plain ``dict`` is wrapped, never treated as a provider (a dict also has
       a callable ``.get``, so a "has .get" test first would silently accept a
       bare dict where a provider is expected);
    3. an object with ``.get`` and ``.prefetch`` passes through;
    4. a path builds a fixture provider;
    5. anything else is a TypeError naming the offending type.
    """
    live = config is not None and _mode_of(config) == MODE_LIVE
    is_provider_object = not isinstance(source, dict) and (
        callable(getattr(source, "get", None))
        and callable(getattr(source, "prefetch", None))
    )

    if live and not is_provider_object:
        if contracts is None:
            raise TypeError(
                "coerce_provider in live mode needs contracts; got None"
            )
        return build_provider(
            config,
            contracts,
            source if isinstance(source, (str, Path)) else None,
            prompt_text=prompt_text,
        )

    if isinstance(source, dict):
        return FixtureProvider(source)

    if is_provider_object:
        return source

    if isinstance(source, (str, Path)):
        return FixtureProvider.from_path(source)

    raise TypeError(
        "cannot build a response provider from "
        f"{type(source).__name__}; expected a dict, a path, or a provider object"
    )
