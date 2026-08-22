"""Tests for the provider seam.

NO NETWORK. The live provider is always driven by a FakeAdapter, so nothing in
this file can make a model call even if the SDK were installed.

The two properties worth breaking a build over are pinned here:
  * live mode can never fall through to canned fixture answers, and
  * a packet with no document content can never buy a paid call.
"""
from __future__ import annotations

import json
import tempfile
import threading
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()

import classifier_config
import classify
import model_adapter
import response_provider
from contracts import load_contracts


# --------------------------------------------------------------------------
# stand-ins
# --------------------------------------------------------------------------
class FakePart:
    kind = "pdf"
    media_type = "application/pdf"
    label = "whole document"
    data = b"%PDF-1.4 fake"
    text = None


class FakePacket:
    """A buildable packet: it carries real document content."""

    def __init__(self, name, handover_mode="pdf_attachment", parts=None,
                 file_hash=None, readability_status="machine_readable"):
        self.current_file_name = name
        self.extension = ".pdf"
        self.readability_status = readability_status
        self.survey_identifier = "GEO_2024_LFS"
        self.survey_identifier_determined = True
        self.source_context = "master"
        self.handover_mode = handover_mode
        self.total_pages = 3
        self.page_selection = (1, 2, 3)
        self.parts = tuple(parts if parts is not None else [FakePart()])
        self.notes = ()
        self.file_hash = file_hash or ("b" * 64)
        self.file_path = f"/tmp/{name}"


def minimal_packet(name, readability_status="machine_readable"):
    """The shape handover.minimal_packet produces: no document at all."""
    packet = FakePacket(name, handover_mode="none", parts=[])
    packet.readability_status = readability_status
    packet.total_pages = None
    packet.page_selection = ()
    packet.notes = ("no document content was attached",)
    packet.file_hash = None
    packet.file_path = None
    return packet


class FakeCache:
    def __init__(self, enabled=False, path=None):
        self.enabled = enabled
        self.path = path


class FakeCostGuard:
    def __init__(self, max_total_model_calls=300):
        self.max_total_model_calls = max_total_model_calls


class FakeModelSettings:
    model_id = "claude-opus-5"
    max_output_tokens = 16000
    effort = "high"
    thinking = True
    structured_outputs = True
    prompt_caching = True
    timeout_seconds = 120.0
    api_key_env = "ANTHROPIC_API_KEY"


class FakeConfig:
    def __init__(self, mode="fixture", responses_path=None, max_workers=4,
                 consecutive_failure_limit=3, cache=None, prompt_version="p1"):
        self.mode = mode
        self.responses_path = responses_path
        self.max_workers = max_workers
        self.consecutive_failure_limit = consecutive_failure_limit
        self.cache = cache or FakeCache()
        self.cost_guard = FakeCostGuard()
        self.prompt_version = prompt_version
        self.model = FakeModelSettings()


VALID_OBJECT = {
    "current_file_name": "GEO_2024_LFS_household_questionnaire.pdf",
    "readability_status": "machine_readable",
    "survey_identifier_determined": True,
    "survey_identifier": "GEO_2024_LFS",
    "destination": "Questionnaires",
    "type_code": "questionnaire",
    "descriptor": "Household",
    "certainty": "sure",
    "evidence": [{"finding": "Numbered questions."}],
}
INVALID_OBJECT = dict(VALID_OBJECT, proposed_file_name="nope.pdf")


class FakeAdapter:
    """Stands in for ModelAdapter. Records every packet it is asked about."""

    def __init__(self, obj=None, valid=True, raises=None, delay=0.0):
        self.seen = []
        self._obj = obj if obj is not None else VALID_OBJECT
        self._valid = valid
        self._raises = raises
        self._delay = delay
        self._lock = threading.Lock()

    def classify(self, packet):
        name = response_provider.packet_file_name(packet)
        with self._lock:
            self.seen.append(name)
        if self._raises is not None:
            raise self._raises
        obj = dict(self._obj)
        obj["current_file_name"] = name
        return model_adapter.AdapterResult(obj=obj, valid=self._valid)

    def attribution(self):
        return {"model_id": "claude-opus-5", "prompt_version": "p1"}


# --------------------------------------------------------------------------
class TestFixtureProvider(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()
        cls.responses = classify.load_responses(_support.RESPONSES)

    def test_serves_the_same_object_as_the_old_lookup(self):
        provider = response_provider.FixtureProvider.from_path(_support.RESPONSES)
        self.assertEqual(len(self.responses), 9)
        for name, expected in self.responses.items():
            self.assertEqual(provider.get(FakePacket(name)), expected)

    def test_missing_entry_raises_keyerror_with_the_original_message(self):
        provider = response_provider.FixtureProvider(self.responses)
        with self.assertRaises(KeyError) as caught:
            provider.get(FakePacket("no_such_file.pdf"))
        message = str(caught.exception)
        self.assertIn("No classifier response for readable file", message)
        self.assertIn("no_such_file.pdf", message)
        self.assertIn("readability_status=machine_readable", message)

    def test_accepts_a_bare_file_name_as_well_as_a_packet(self):
        provider = response_provider.FixtureProvider(self.responses)
        name = "GEO_2024_LFS_household_questionnaire.pdf"
        self.assertEqual(provider.get(name), self.responses[name])

    def test_wants_no_packets_and_prefetch_is_a_noop(self):
        provider = response_provider.FixtureProvider(self.responses)
        self.assertFalse(provider.wants_packets)
        self.assertIsNone(provider.prefetch([FakePacket("a.pdf")]))

    def test_telemetry_reports_zero_calls(self):
        provider = response_provider.FixtureProvider.from_path(_support.RESPONSES)
        provider.get(FakePacket("GEO_2024_LFS_household_questionnaire.pdf"))
        telemetry = provider.telemetry()
        self.assertEqual(telemetry["provider"], "fixture")
        self.assertEqual(telemetry["calls_made"], 0)
        self.assertEqual(telemetry["served"], 1)

    def test_module_does_not_import_classify_at_module_scope(self):
        # classify.py imports this module, so a module-level import back would be
        # a circular import on a partially initialised module.
        self.assertFalse(hasattr(response_provider, "classify"))
        source = Path(response_provider.__file__).read_text(encoding="utf-8")
        self.assertNotIn("import classify", source)


class TestUnbuildablePackets(unittest.TestCase):
    """A packet with no document must never reach a paid call."""

    def setUp(self):
        self.adapter = FakeAdapter()
        self.provider = response_provider.LiveModelProvider(
            FakeConfig(mode="live"), contracts=None, adapter=self.adapter
        )

    def test_get_raises_and_never_calls_the_model(self):
        with self.assertRaises(response_provider.UnbuildablePacketError):
            self.provider.get(minimal_packet("scanned_form.pdf"))
        self.assertEqual(self.adapter.seen, [])

    def test_prefetch_raises_before_any_worker_starts(self):
        packets = [FakePacket("good.pdf"), minimal_packet("empty.pdf")]
        with self.assertRaises(response_provider.UnbuildablePacketError):
            self.provider.prefetch(packets)
        self.assertEqual(self.adapter.seen, [])

    def test_a_packet_with_no_parts_is_unbuildable(self):
        packet = FakePacket("x.pdf", parts=[])
        self.assertTrue(response_provider.packet_is_unbuildable(packet))
        with self.assertRaises(response_provider.UnbuildablePacketError):
            self.provider.get(packet)

    def test_helper_recognises_the_shapes(self):
        self.assertTrue(response_provider.packet_is_unbuildable(None))
        self.assertTrue(response_provider.packet_is_unbuildable(minimal_packet("a.pdf")))
        self.assertFalse(response_provider.packet_is_unbuildable(FakePacket("a.pdf")))


class TestLiveProvider(unittest.TestCase):
    def make(self, adapter=None, **config_kwargs):
        adapter = adapter or FakeAdapter()
        provider = response_provider.LiveModelProvider(
            FakeConfig(mode="live", **config_kwargs), contracts=None, adapter=adapter
        )
        return provider, adapter

    def test_prefetch_then_get(self):
        provider, adapter = self.make()
        packets = [FakePacket(f"file{i}.pdf") for i in range(3)]
        provider.prefetch(packets)
        self.assertEqual(sorted(adapter.seen), ["file0.pdf", "file1.pdf", "file2.pdf"])
        for packet in packets:
            self.assertEqual(
                provider.get(packet)["current_file_name"], packet.current_file_name
            )

    def test_prefetch_calls_the_adapter_once_per_packet(self):
        provider, adapter = self.make()
        packets = [FakePacket(f"file{i}.pdf") for i in range(5)]
        provider.prefetch(packets)
        provider.prefetch(packets)          # already resolved: no second call
        [provider.get(p) for p in packets]
        self.assertEqual(len(adapter.seen), 5)

    def test_results_are_independent_of_worker_count(self):
        packets = [FakePacket(f"file{i}.pdf") for i in range(6)]
        outputs = []
        for workers in (1, 4):
            provider, _ = self.make(max_workers=workers)
            provider.prefetch(packets)
            outputs.append([provider.get(p) for p in packets])
        self.assertEqual(outputs[0], outputs[1])

    def test_get_without_prefetch_raises_rather_than_calling(self):
        provider, adapter = self.make()
        with self.assertRaises(response_provider.ProviderError):
            provider.get(FakePacket("never_prefetched.pdf"))
        self.assertEqual(adapter.seen, [])

    def test_synchronous_get_is_opt_in(self):
        adapter = FakeAdapter()
        provider = response_provider.LiveModelProvider(
            FakeConfig(mode="live"), contracts=None, adapter=adapter,
            allow_synchronous_get=True,
        )
        self.assertEqual(
            provider.get(FakePacket("one.pdf"))["current_file_name"], "one.pdf"
        )
        self.assertEqual(adapter.seen, ["one.pdf"])

    def test_an_invalid_object_is_returned_unchanged_not_raised(self):
        """The schema gate downstream turns this into block_batch. The provider
        must not swallow it and must not fabricate a passing object."""
        contracts = load_contracts()
        adapter = FakeAdapter(obj=INVALID_OBJECT, valid=False)
        provider, _ = self.make(adapter=adapter)
        packet = FakePacket("bad.pdf")
        provider.prefetch([packet])
        served = provider.get(packet)
        self.assertIn("proposed_file_name", served)
        self.assertFalse(provider.is_valid(packet))
        with self.assertRaises(Exception):
            contracts.validate_classifier_output(served)

    def test_a_model_call_error_drains_the_pool_then_raises(self):
        adapter = FakeAdapter(raises=model_adapter.ModelCallError("outage"))
        provider, _ = self.make(adapter=adapter, max_workers=2)
        with self.assertRaises(model_adapter.ModelCallError):
            provider.prefetch([FakePacket(f"f{i}.pdf") for i in range(4)])

    def test_circuit_breaker_stops_submitting_new_work(self):
        adapter = FakeAdapter(raises=model_adapter.ModelCallError("outage"))
        provider, _ = self.make(adapter=adapter, max_workers=1,
                                consecutive_failure_limit=3)
        with self.assertRaises(model_adapter.ModelCallError):
            provider.prefetch([FakePacket(f"f{i}.pdf") for i in range(20)])
        # 20 packets, but the breaker trips after 3 consecutive failures.
        self.assertLessEqual(len(adapter.seen), 5)
        self.assertGreaterEqual(provider.telemetry()["skipped_after_breaker"], 1)

    def test_telemetry_has_attribution_and_no_secrets(self):
        provider, _ = self.make()
        packet = FakePacket("a.pdf")
        provider.prefetch([packet])
        telemetry = provider.telemetry()
        self.assertEqual(telemetry["provider"], "live")
        self.assertEqual(telemetry["documents_called"], 1)
        self.assertEqual(telemetry["attribution"]["model_id"], "claude-opus-5")
        blob = json.dumps(telemetry, default=str)
        self.assertNotIn("api_key", blob)
        self.assertNotIn("%PDF", blob)


class TestResponseCache(unittest.TestCase):
    def make(self, tmpdir, adapter=None, prompt_version="p1"):
        adapter = adapter or FakeAdapter()
        config = FakeConfig(
            mode="live",
            cache=FakeCache(enabled=True, path=Path(tmpdir) / "model_cache.json"),
            prompt_version=prompt_version,
        )
        provider = response_provider.LiveModelProvider(
            config, contracts=None, adapter=adapter
        )
        return provider, adapter, config

    def test_a_cache_hit_makes_no_call(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            packet = FakePacket("a.pdf", file_hash="c" * 64)
            first, adapter_one, _ = self.make(tmpdir)
            first.prefetch([packet])
            self.assertEqual(len(adapter_one.seen), 1)

            second, adapter_two, _ = self.make(tmpdir)
            second.prefetch([packet])
            self.assertEqual(adapter_two.seen, [])
            self.assertEqual(second.get(packet)["current_file_name"], "a.pdf")
            self.assertEqual(second.telemetry()["cache_hits"], 1)

    def test_the_cache_key_changes_with_the_prompt_version(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            packet = FakePacket("a.pdf", file_hash="d" * 64)
            first, _, _ = self.make(tmpdir, prompt_version="p1")
            first.prefetch([packet])

            second, adapter_two, _ = self.make(tmpdir, prompt_version="p2")
            second.prefetch([packet])
            self.assertEqual(adapter_two.seen, ["a.pdf"])   # a miss, as it must be

    def test_an_invalid_object_is_never_written_to_disk(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            adapter = FakeAdapter(obj=INVALID_OBJECT, valid=False)
            provider, _, config = self.make(tmpdir, adapter=adapter)
            provider.prefetch([FakePacket("bad.pdf", file_hash="e" * 64)])
            path = Path(config.cache.path)
            if path.exists():
                self.assertEqual(json.loads(path.read_text(encoding="utf-8")), {})

    def test_a_packet_without_a_hash_is_not_cached(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            packet = FakePacket("a.pdf")
            packet.file_hash = None
            provider, _, config = self.make(tmpdir)
            provider.prefetch([packet])
            self.assertFalse(Path(config.cache.path).exists())

    def test_a_corrupt_cache_is_ignored_not_fatal(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            path = Path(tmpdir) / "model_cache.json"
            path.write_text("{not json", encoding="utf-8")
            provider, adapter, _ = self.make(tmpdir)
            with self.assertWarns(UserWarning):
                provider.prefetch([FakePacket("a.pdf", file_hash="f" * 64)])
            self.assertEqual(adapter.seen, ["a.pdf"])


class TestBuildProvider(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()

    def test_fixture_mode_builds_a_fixture_provider(self):
        config = FakeConfig(mode="fixture", responses_path=_support.RESPONSES)
        provider = response_provider.build_provider(config, self.contracts)
        self.assertIsInstance(provider, response_provider.FixtureProvider)

    def test_fixture_mode_never_constructs_an_adapter(self):
        original = model_adapter.ModelAdapter

        class Exploding:
            def __init__(self, *args, **kwargs):
                raise AssertionError("fixture mode must not construct an adapter")

        model_adapter.ModelAdapter = Exploding
        try:
            config = FakeConfig(mode="fixture", responses_path=_support.RESPONSES)
            provider = response_provider.build_provider(config, self.contracts)
            provider.get(FakePacket("GEO_2024_LFS_household_questionnaire.pdf"))
        finally:
            model_adapter.ModelAdapter = original

    def test_live_mode_builds_a_live_provider(self):
        provider = response_provider.build_provider(
            FakeConfig(mode="live"), self.contracts, adapter=FakeAdapter()
        )
        self.assertIsInstance(provider, response_provider.LiveModelProvider)
        self.assertNotIsInstance(provider, response_provider.FixtureProvider)

    def test_live_mode_never_falls_through_to_fixture_answers(self):
        """The dangerous failure: a live banner over canned answers."""
        config = FakeConfig(mode="live", responses_path=_support.RESPONSES)
        provider = response_provider.build_provider(
            config, self.contracts, _support.RESPONSES, adapter=FakeAdapter()
        )
        self.assertEqual(provider.name, "live")
        self.assertNotIsInstance(provider, response_provider.FixtureProvider)

    def test_mode_is_normalised_not_guessed(self):
        provider = response_provider.build_provider(
            FakeConfig(mode="  LIVE  "), self.contracts, adapter=FakeAdapter()
        )
        self.assertEqual(provider.name, "live")

    def test_an_unknown_mode_raises_instead_of_defaulting(self):
        config = FakeConfig(mode="offline", responses_path=_support.RESPONSES)
        with self.assertRaises(response_provider.ProviderError):
            response_provider.build_provider(config, self.contracts)

    def test_live_mode_without_contracts_raises(self):
        with self.assertRaises(TypeError):
            response_provider.build_provider(FakeConfig(mode="live"), None)

    def test_fixture_mode_without_a_path_raises(self):
        with self.assertRaises(response_provider.ProviderError):
            response_provider.build_provider(FakeConfig(mode="fixture"), self.contracts)


class TestAgainstRealHandoverPackets(unittest.TestCase):
    """The unbuildable guard, against the packets handover actually produces.

    ``handover.build_packet`` never raises: a file it cannot prepare comes back
    marked ``buildable: False``. That flag is the only thing standing between a
    broken file and a paid call on nothing, so it is tested against the real
    builder, not a stand-in.
    """

    @classmethod
    def setUpClass(cls):
        import classifier_config
        import handover

        cls.handover = handover
        cls.config = classifier_config.default_config()
        cls.contracts = load_contracts()

    def real_packet(self, file_name, status="machine_readable"):
        return self.handover.build_packet(
            str(_support.DOC_DIR / file_name), status,
            "GEO_2024_LFS", "master", self.config,
        )

    def live_provider(self, adapter=None):
        adapter = adapter or FakeAdapter()
        return response_provider.LiveModelProvider(
            FakeConfig(mode="live"), contracts=None, adapter=adapter
        ), adapter

    def test_a_real_buildable_packet_is_accepted(self):
        packet = self.real_packet("GEO_2024_LFS_household_questionnaire.pdf")
        self.assertTrue(packet["buildable"])
        self.assertFalse(response_provider.packet_is_unbuildable(packet))
        provider, adapter = self.live_provider()
        provider.prefetch([packet])
        self.assertEqual(adapter.seen, ["GEO_2024_LFS_household_questionnaire.pdf"])
        self.assertEqual(
            provider.get(packet)["current_file_name"],
            "GEO_2024_LFS_household_questionnaire.pdf",
        )

    def test_the_minimal_packet_never_reaches_the_model(self):
        packet = self.handover.minimal_packet("anything.pdf", "machine_readable")
        self.assertTrue(response_provider.packet_is_unbuildable(packet))
        provider, adapter = self.live_provider()
        with self.assertRaises(response_provider.UnbuildablePacketError):
            provider.get(packet)
        with self.assertRaises(response_provider.UnbuildablePacketError):
            provider.prefetch([packet])
        self.assertEqual(adapter.seen, [])

    def test_files_handover_could_not_prepare_never_reach_the_model(self):
        cases = [("notes.xyz", "machine_readable"),
                 ("empty.pdf", "empty"),
                 ("broken.pdf", "corrupted")]
        for file_name, status in cases:
            with self.subTest(file=file_name):
                packet = self.real_packet(file_name, status)
                self.assertFalse(packet["buildable"])
                provider, adapter = self.live_provider()
                with self.assertRaises(response_provider.UnbuildablePacketError) as caught:
                    provider.prefetch([packet])
                # the reason handover recorded is carried into the error
                self.assertIn(packet["unbuildable_reason"], str(caught.exception))
                self.assertEqual(adapter.seen, [])

    def test_one_unbuildable_packet_stops_the_whole_prefetch(self):
        good = self.real_packet("GEO_2024_LFS_household_questionnaire.pdf")
        bad = self.handover.minimal_packet("bad.pdf", "machine_readable")
        provider, adapter = self.live_provider()
        with self.assertRaises(response_provider.UnbuildablePacketError):
            provider.prefetch([good, bad])
        self.assertEqual(adapter.seen, [])

    def test_the_frozen_config_drives_the_live_provider(self):
        import dataclasses

        live_config = dataclasses.replace(self.config, mode="live")
        provider = response_provider.build_provider(
            live_config, self.contracts, adapter=FakeAdapter()
        )
        self.assertEqual(provider.name, "live")
        self.assertEqual(provider.max_workers, self.config.max_workers)
        self.assertNotIsInstance(provider, response_provider.FixtureProvider)

    def test_the_frozen_config_in_fixture_mode_builds_a_fixture_provider(self):
        provider = response_provider.build_provider(self.config, self.contracts)
        self.assertIsInstance(provider, response_provider.FixtureProvider)


class TestCoerceProvider(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.contracts = load_contracts()
        cls.responses = classify.load_responses(_support.RESPONSES)

    def test_a_dict_is_wrapped_not_passed_through(self):
        # branch order matters: a dict also has a callable .get
        provider = response_provider.coerce_provider(self.responses)
        self.assertIsInstance(provider, response_provider.FixtureProvider)

    def test_a_path_becomes_a_fixture_provider(self):
        provider = response_provider.coerce_provider(str(_support.RESPONSES))
        self.assertIsInstance(provider, response_provider.FixtureProvider)

    def test_a_provider_object_passes_through(self):
        original = response_provider.FixtureProvider(self.responses)
        self.assertIs(response_provider.coerce_provider(original), original)

    def test_an_injected_fake_wins_over_live_mode(self):
        fake = response_provider.LiveModelProvider(
            FakeConfig(mode="live"), contracts=None, adapter=FakeAdapter()
        )
        self.assertIs(
            response_provider.coerce_provider(fake, FakeConfig(mode="live"), self.contracts),
            fake,
        )

    def test_live_mode_wins_over_a_responses_path(self):
        """A live invocation may still carry --responses; it must be ignored."""
        provider = response_provider.coerce_provider(
            _support.RESPONSES, FakeConfig(mode="live"), self.contracts
        )
        self.assertEqual(provider.name, "live")
        self.assertNotIsInstance(provider, response_provider.FixtureProvider)

    def test_live_mode_without_contracts_raises(self):
        with self.assertRaises(TypeError):
            response_provider.coerce_provider(
                _support.RESPONSES, FakeConfig(mode="live"), None
            )

    def test_junk_raises_a_typeerror_naming_the_type(self):
        with self.assertRaises(TypeError) as caught:
            response_provider.coerce_provider(42)
        self.assertIn("int", str(caught.exception))

    def test_no_config_defaults_to_fixture_behaviour(self):
        provider = response_provider.coerce_provider(_support.RESPONSES)
        name = "GEO_2024_LFS_household_questionnaire.pdf"
        self.assertEqual(provider.get(FakePacket(name)), self.responses[name])


class TestLiveNeverFallsBackToCannedAnswers(unittest.TestCase):
    """The one invariant this module exists to hold.

    A live run must never be served fixture answers: that failure prints a live
    banner, costs nothing, and produces outputs nobody can tell apart from a
    real run. Every source shape a caller might pass has to lose to live mode.
    """

    def setUp(self):
        self.contracts = load_contracts()
        self.config = FakeConfig(mode="live")

    def assert_live(self, provider):
        self.assertIsInstance(provider, response_provider.LiveModelProvider)
        self.assertNotIsInstance(provider, response_provider.FixtureProvider)

    def test_a_dict_of_canned_answers_loses_to_live_mode(self):
        canned = {"GEO_2024_LFS_household_questionnaire.pdf": VALID_OBJECT}
        self.assert_live(
            response_provider.coerce_provider(canned, self.config, self.contracts)
        )

    def test_a_responses_path_loses_to_live_mode(self):
        self.assert_live(
            response_provider.coerce_provider(
                _support.RESPONSES, self.config, self.contracts
            )
        )

    def test_none_still_builds_a_live_provider(self):
        self.assert_live(
            response_provider.coerce_provider(None, self.config, self.contracts)
        )

    def test_an_injected_provider_object_still_passes_through(self):
        # The test seam: a caller holding a provider chose it deliberately.
        sentinel = response_provider.LiveModelProvider(
            FakeConfig(mode="live"), contracts=None, adapter=FakeAdapter()
        )
        self.assertIs(
            response_provider.coerce_provider(sentinel, self.config, self.contracts),
            sentinel,
        )


class TestCostGuardIsActuallyWired(unittest.TestCase):
    """Against the REAL config, not a stand-in.

    The budget used to read a key the shipped config did not have, so it was
    never built and nothing counted billable sends. Its unit tests passed
    because they invented a config shape production never constructs. These
    tests use the real loader, which is the only way that gap stays closed.
    """

    def test_the_real_default_config_yields_a_limit(self):
        config = classifier_config.default_config()
        limit = response_provider._cost_guard_limit(config)
        self.assertIsNotNone(limit)
        # The honest worst case: files x repair rounds x transient attempts.
        self.assertEqual(
            limit,
            config.cost.max_files_per_run
            * config.retry.repair_total_calls
            * config.retry.transient_total_calls,
        )

    def test_the_committed_yaml_yields_the_same_limit(self):
        path = Path(classifier_config.__file__).resolve().parent / "classifier_config.yaml"
        config = classifier_config.load_classifier_config(path)
        self.assertEqual(response_provider._cost_guard_limit(config), 300)

    def test_the_limit_covers_the_worst_case_rather_than_the_file_count(self):
        config = classifier_config.default_config()
        limit = response_provider._cost_guard_limit(config)
        self.assertGreater(limit, config.cost.max_files_per_run)

    def test_paid_answers_survive_a_failure_and_are_not_bought_twice(self):
        # The disk answer cache used to need a config key the loader rejected,
        # so it never ran at all: a transport failure on file 40 of 50 threw
        # away 39 answers already paid for, and a rerun paid for them again.
        class Cache:
            enabled = True

        with tempfile.TemporaryDirectory() as tmp:
            Cache.responses_path = str(Path(tmp) / "answers.json")
            config = FakeConfig(mode="live", cache=Cache())

            good = FakePacket("kept.pdf", file_hash="a" * 64)
            adapter = FakeAdapter()
            provider = response_provider.LiveModelProvider(
                config, contracts=None, adapter=adapter
            )
            provider.prefetch([good])
            self.assertEqual(adapter.seen, ["kept.pdf"])
            self.assertTrue(Path(Cache.responses_path).is_file())

            # A second provider, same config: the answer comes off disk and the
            # model is not asked again.
            adapter2 = FakeAdapter()
            provider2 = response_provider.LiveModelProvider(
                config, contracts=None, adapter=adapter2
            )
            provider2.prefetch([good])
            self.assertEqual(adapter2.seen, [])
            self.assertEqual(provider2.telemetry()["cache_hits"], 1)
            self.assertEqual(provider2.get(good), provider.get(good))

    def test_an_invalid_answer_is_never_cached(self):
        # A schema failure has to stay reproducible on a rerun.
        class Cache:
            enabled = True

        with tempfile.TemporaryDirectory() as tmp:
            Cache.responses_path = str(Path(tmp) / "answers.json")
            config = FakeConfig(mode="live", cache=Cache())
            packet = FakePacket("bad.pdf", file_hash="b" * 64)
            provider = response_provider.LiveModelProvider(
                config, contracts=None,
                adapter=FakeAdapter(obj=INVALID_OBJECT, valid=False),
            )
            provider.prefetch([packet])
            self.assertFalse(Path(Cache.responses_path).exists())

    def test_the_answer_cache_is_independent_of_prompt_caching(self):
        # One switch used to drive two unrelated caches: turning prompt caching
        # off to force fresh answers also made every file re-pay the prefix.
        class Cache:
            enabled = False
            responses_path = "/tmp/does-not-need-to-exist.json"

        class Config:
            cache = Cache()
            pages = None
            model = None
            prompt_version = "p1"

        provider = response_provider.LiveModelProvider.__new__(
            response_provider.LiveModelProvider
        )
        provider.config = Config()
        self.assertEqual(
            provider._cache_path(), Path("/tmp/does-not-need-to-exist.json")
        )


if __name__ == "__main__":
    unittest.main()
