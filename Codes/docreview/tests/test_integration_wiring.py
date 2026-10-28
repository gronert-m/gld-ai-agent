"""Integration: the provider seam, the packets, and the new contract fields.

These pin the wiring, not the modules behind it. The four things worth breaking
a build over:

  * an UNREADABLE file never reaches the provider (it would be a paid call on a
    file nobody can read);
  * an UNBUILDABLE packet is recorded and skipped, never sent with no content;
  * the COST GUARD refuses before the first packet and the first call;
  * a live CLASSIFIER still moves nothing - filing is a separate switch.

No test here makes a network call. The live-shaped provider is a fake.
"""
from __future__ import annotations

import copy
import dataclasses
import json
import tempfile
import unittest
from pathlib import Path

import _support
_support.ensure_fixtures()

import assemble
import blocking as blocking_mod
import classifier_config
import classify
import handover
import intake
import readability
import response_provider
import run_full
import run_read_path
from contracts import load_contracts
from vendored import sha256_file


RUN_ID = "WIRE"
TS = "1970-01-01T00:00:00Z"
UNREADABLE_FIXTURES = ("broken.pdf", "encrypted.pdf", "empty.pdf", "notes.xyz")


def hash_tree(root: Path) -> dict[str, str]:
    return {
        str(p.relative_to(root)): sha256_file(p)
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


class FakeLiveProvider:
    """A live-shaped provider that never touches a network.

    It asserts the two things the real one depends on: it is handed content
    packets (not bare file names), and every packet it is given is buildable.
    """

    name = "live"
    wants_packets = True

    def __init__(self, answers: dict) -> None:
        self.answers = answers
        self.prefetched: list[str] = []
        self.asked: list[str] = []

    def prefetch(self, packets) -> None:
        for packet in packets:
            assert isinstance(packet, dict), f"not a packet: {packet!r}"
            assert packet.get("buildable"), f"unbuildable packet reached the model: {packet!r}"
            assert packet.get("payload_kind") in ("document", "text")
            self.prefetched.append(packet["current_file_name"])

    def get(self, packet):
        assert isinstance(packet, dict), (
            f"the live provider was handed {type(packet).__name__}, not a packet"
        )
        name = packet["current_file_name"]
        self.asked.append(name)
        return self.answers[name]

    def telemetry(self) -> dict:
        return {"provider": "fake", "files": len(self.asked)}


class ExplodingProvider:
    """Answers nothing. Any call means something reached the model that must not."""

    name = "exploding"
    wants_packets = False

    def prefetch(self, packets):
        raise AssertionError(f"prefetch must not be called: {packets!r}")

    def get(self, packet):
        raise AssertionError(f"the provider must not be asked about {packet!r}")


def canned() -> dict:
    return classify.load_responses(_support.RESPONSES)


# ---------------------------------------------------------------------------
# the provider seam
# ---------------------------------------------------------------------------
class TestProviderSeam(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()
        cls.responses = canned()

    def test_dict_path_and_provider_are_interchangeable(self):
        args = ("GEO_2024_LFS_household_questionnaire.pdf", "machine_readable")
        from_dict = classify.classify(*args, self.responses, self.c)
        from_path = classify.classify(*args, _support.RESPONSES, self.c)
        from_provider = classify.classify(
            *args, response_provider.FixtureProvider(self.responses), self.c
        )
        self.assertEqual(from_dict, from_path)
        self.assertEqual(from_dict, from_provider)
        self.assertEqual(from_dict.type_code, "questionnaire")

    def test_unreadable_short_circuit_stays_ahead_of_the_provider(self):
        # An unreadable file must be decided without asking anyone: reaching the
        # provider here is a paid call on a file that carries nothing to read.
        for status in ("encrypted", "corrupted", "empty", "unsupported"):
            result = classify.classify("x.pdf", status, ExplodingProvider(), self.c)
            self.assertTrue(result.unreadable)
            self.assertEqual(result.type_code, "unreadable")
            self.assertIn("file_unreadable", result.blocking_flags)

    def test_missing_fixture_answer_still_raises_key_error(self):
        with self.assertRaises(KeyError):
            classify.classify("no_such_file.pdf", "machine_readable", self.responses, self.c)

    def test_document_year_stated_is_captured(self):
        answers = copy.deepcopy(self.responses)
        answers["GEO_2024_LFS_annual_report_2024.pdf"]["document_year_stated"] = 2019
        result = classify.classify(
            "GEO_2024_LFS_annual_report_2024.pdf", "machine_readable", answers, self.c
        )
        self.assertEqual(result.document_year_stated, 2019)

    def test_absent_document_year_is_none(self):
        result = classify.classify(
            "GEO_2024_LFS_annual_report_2024.pdf", "machine_readable", self.responses, self.c
        )
        self.assertIsNone(result.document_year_stated)


# ---------------------------------------------------------------------------
# packets: what is sent, and what is never sent
# ---------------------------------------------------------------------------
class TestPacketsAndSkips(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()
        cls.config = classifier_config.default_config()

    def test_fixture_run_builds_no_packets(self):
        # A fixture run must not read a single document byte: no handover, no
        # cost, and the golden read path stays exactly what it was.
        result = run_read_path.run_read_path(
            _support.DOC_DIR, _support.RESPONSES, self.c, RUN_ID, TS
        )
        self.assertEqual(result.summary["files_sent_to_model"], 0)
        self.assertEqual(result.summary["skipped_before_classifier"], {})
        self.assertEqual(result.summary["classifier_mode"], "fixture")

    def test_unreadable_files_get_no_packet(self):
        manifest = intake.scan(_support.DOC_DIR, self.c.readme_filename())
        ratings = {rec.name: readability.rate(rec.path) for rec in manifest.files}
        packets, skipped = run_read_path.build_packets(manifest, ratings, self.c, self.config)
        for name in UNREADABLE_FIXTURES:
            self.assertNotIn(name, packets)
            self.assertNotIn(name, skipped)
        self.assertEqual(len(packets), 9)

    def test_live_provider_receives_packets_and_never_the_unreadable_ones(self):
        provider = FakeLiveProvider(canned())
        result = run_read_path.run_read_path(
            _support.DOC_DIR, None, self.c, RUN_ID, TS,
            config=self.config, provider=provider,
        )
        self.assertEqual(len(provider.prefetched), 9)
        for name in UNREADABLE_FIXTURES:
            self.assertNotIn(name, provider.prefetched)
            self.assertNotIn(name, provider.asked)
        # Same verdicts as the fixture run: the seam changed, nothing else did.
        self.assertEqual(result.summary["auto_file"], 3)
        self.assertEqual(result.summary["needs_human"], 10)

    def test_unbuildable_packet_is_recorded_and_skipped(self):
        with tempfile.TemporaryDirectory() as base:
            survey = _support.copy_clean_survey(Path(base))
            doc = survey / "Doc"
            # Readable as text, but far under the substantive-text floor, so
            # handover refuses to hand it over.
            (doc / "stub.txt").write_text("hi", encoding="utf-8")

            answers = classify.load_responses(_support.CLEAN_RESPONSES)
            provider = FakeLiveProvider(answers)
            result = run_read_path.run_read_path(
                doc, None, self.c, RUN_ID, TS, config=self.config, provider=provider,
            )

            self.assertNotIn("stub.txt", provider.prefetched)
            self.assertNotIn("stub.txt", provider.asked)
            self.assertIn("stub.txt", result.summary["skipped_before_classifier"])

            row = next(r for r in result.rows if r["original_filename"] == "stub.txt")
            self.assertEqual(row["recommended_action"], "needs_human")
            self.assertIn("file_unreadable", row["blocking_conditions"])
            self.assertIn("No document could be handed", row["evidence_summary"])

            outcome = next(
                v for k, v in result.summary["skipped_before_classifier"].items()
                if k == "stub.txt"
            )
            self.assertIn("substantive", outcome)


# ---------------------------------------------------------------------------
# cost guard
# ---------------------------------------------------------------------------
class TestCostGuard(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def _config(self, limit: int):
        return dataclasses.replace(
            classifier_config.default_config(),
            cost=classifier_config.CostSettings(max_files_per_run=limit),
        )

    def test_refuses_before_any_packet_or_call(self):
        provider = FakeLiveProvider(canned())
        with self.assertRaises(run_read_path.CostGuardExceeded) as ctx:
            run_read_path.run_read_path(
                _support.DOC_DIR, None, self.c, RUN_ID, TS,
                config=self._config(2), provider=provider,
            )
        # Nothing was prepared and nothing was asked: the refusal is free.
        self.assertEqual(provider.prefetched, [])
        self.assertEqual(provider.asked, [])
        message = str(ctx.exception)
        self.assertIn("9 files", message)
        self.assertIn("max_files_per_run is 2", message)

    def test_limit_at_the_boundary_allows_the_run(self):
        provider = FakeLiveProvider(canned())
        result = run_read_path.run_read_path(
            _support.DOC_DIR, None, self.c, RUN_ID, TS,
            config=self._config(9), provider=provider,
        )
        self.assertEqual(result.summary["files_sent_to_model"], 9)

    def test_guard_counts_model_bound_files_only(self):
        # 13 intake files, 4 unreadable, so 9 count. A limit of 9 passes and a
        # limit of 8 does not - the unreadable four are never in the number.
        run_read_path.check_cost_guard(9, self._config(9))
        with self.assertRaises(run_read_path.CostGuardExceeded):
            run_read_path.check_cost_guard(9, self._config(8))

    def test_fixture_run_is_never_refused(self):
        # A fixture run costs nothing, so the guard must not stand in its way.
        result = run_read_path.run_read_path(
            _support.DOC_DIR, _support.RESPONSES, self.c, RUN_ID, TS, config=self._config(1),
        )
        self.assertEqual(result.summary["total_files"], 13)


# ---------------------------------------------------------------------------
# document_year_mismatch
# ---------------------------------------------------------------------------
class TestDocumentYearMismatch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def _run(self, years: dict[str, int | None]):
        answers = canned()
        for name, year in years.items():
            answers[name]["document_year_stated"] = year
        return run_read_path.run_read_path(
            _support.DOC_DIR, None, self.c, RUN_ID, TS,
            config=classifier_config.default_config(),
            provider=FakeLiveProvider(answers),
        )

    # CHANGED (2026-10-27, check audit): the contract said
    # route_to_human_review, and the file went to a person. It says flag
    # now: the file is filed under the folder year, and the row carries the
    # flag and the stated year for the screen. The owner: "checks flag,
    # never block". The test was
    # test_mismatch_routes_to_a_human_without_halting_for_it.
    def test_action_comes_from_the_contract(self):
        self.assertEqual(
            self.c.blocking_action("document_year_mismatch"), "flag"
        )

    def test_mismatch_is_a_flag_and_the_file_still_files(self):
        result = self._run({"confident_but_wrong.pdf": 2019})
        self.assertEqual([], result.blocking.per_file["confident_but_wrong.pdf"])
        self.assertIn("document_year_mismatch",
                      result.blocking.flags_per_file["confident_but_wrong.pdf"])
        row = next(r for r in result.rows if r["original_filename"] == "confident_but_wrong.pdf")
        self.assertEqual(row["recommended_action"], "auto_file")
        self.assertEqual(["document_year_mismatch"], row["flags"])
        self.assertEqual(2019, row["document_year_stated"])
        # It is no batch stop: the code is not among the batch conditions
        # and it contributes nothing to the halt.
        self.assertNotIn("document_year_mismatch", result.blocking.batch)

    def test_matching_year_raises_nothing(self):
        result = self._run({"confident_but_wrong.pdf": 2024})
        self.assertEqual(result.blocking.per_file["confident_but_wrong.pdf"], [])
        row = next(r for r in result.rows if r["original_filename"] == "confident_but_wrong.pdf")
        self.assertEqual(row["recommended_action"], "auto_file")

    def test_absent_year_raises_nothing(self):
        result = self._run({})
        self.assertEqual(result.blocking.per_file["confident_but_wrong.pdf"], [])

    def test_no_folder_year_means_no_check(self):
        # An unparseable folder gives no year to compare against, so the check
        # must stay silent rather than invent a mismatch.
        manifest = intake.scan(_support.DOC_DIR, self.c.readme_filename())
        manifest.survey_id = None
        manifest.survey_identifier_ok = False
        results = {
            rec.name: classify.ClassifyResult(
                file_name=rec.name,
                readability_status="machine_readable",
                document_year_stated=1999,
            )
            for rec in manifest.files
        }
        out = blocking_mod.evaluate(manifest, results, {}, self.c)
        for codes in out.per_file.values():
            self.assertNotIn("document_year_mismatch", codes)


# ---------------------------------------------------------------------------
# the new taxonomy fields
# ---------------------------------------------------------------------------
class TestNewTaxonomyTypes(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_data_layout_prefix_and_destination(self):
        parts = {"type_code": "data_layout", "descriptor": "Main", "ext": ".xlsx"}
        name = assemble.build_name("GEO_2024_LFS", parts, self.c, ext=".xlsx")
        self.assertEqual(name, "GEO_2024_LFS_DataLayout-Main.xlsx")
        prefix, destination = self.c.type_prefix_and_destination("data_layout")
        self.assertEqual(prefix, "DataLayout-")
        self.assertEqual(destination, "Questionnaires")
        self.assertTrue(assemble.check_name(name, destination, ".xlsx", self.c).all_pass)

    def test_questionnaire_support_prefix_and_destination(self):
        parts = {"type_code": "questionnaire_support", "descriptor": "ShowCards", "ext": ".pdf"}
        name = assemble.build_name("GEO_2024_LFS", parts, self.c, ext=".pdf")
        self.assertEqual(name, "GEO_2024_LFS_QSup-ShowCards.pdf")
        prefix, destination = self.c.type_prefix_and_destination("questionnaire_support")
        self.assertEqual(prefix, "QSup-")
        self.assertEqual(destination, "Questionnaires")
        self.assertTrue(assemble.check_name(name, destination, ".pdf", self.c).all_pass)

    def test_neither_new_type_takes_the_questionnaire_prefix(self):
        for type_code in ("data_layout", "questionnaire_support"):
            prefix, _ = self.c.type_prefix_and_destination(type_code)
            self.assertNotEqual(prefix, "Q-")


class TestOtherDestination(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_ai_choice_wins_for_the_other_hatch(self):
        self.assertEqual(
            assemble.resolve_destination("other", "Questionnaires", self.c), "Questionnaires"
        )
        self.assertEqual(
            assemble.resolve_destination("other", "Technical", self.c), "Technical"
        )

    def test_doc_prefixed_choice_is_accepted(self):
        self.assertEqual(
            assemble.resolve_destination("other", "Doc/Questionnaires", self.c), "Questionnaires"
        )

    def test_unclear_choice_falls_back_to_the_taxonomy_default(self):
        entry = assemble.taxonomy_entry("other", self.c)
        self.assertEqual(entry["destination_chosen_by"], "ai")
        self.assertEqual(list(entry["destination_options"]), ["Questionnaires", "Technical"])
        self.assertEqual(assemble.resolve_destination("other", None, self.c), entry["destination"])
        self.assertEqual(assemble.resolve_destination("other", None, self.c), "Technical")

    def test_standard_types_pass_through_untouched(self):
        # Deterministic checks downstream catch a wrong folder; silently
        # rewriting it here would hide the problem instead.
        self.assertEqual(
            assemble.resolve_destination("questionnaire", "Technical", self.c), "Technical"
        )
        self.assertIsNone(assemble.resolve_destination("questionnaire", None, self.c))
        self.assertIsNone(assemble.resolve_destination("unknown", None, self.c))
        self.assertIsNone(assemble.resolve_destination(None, None, self.c))


# ---------------------------------------------------------------------------
# a live classifier still moves nothing
# ---------------------------------------------------------------------------
class TestLiveClassifierCannotFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_live_classifier_with_dry_run_filing_moves_nothing(self):
        with tempfile.TemporaryDirectory() as base:
            survey = _support.copy_clean_survey(Path(base))
            doc = survey / "Doc"
            before = hash_tree(survey)

            provider = FakeLiveProvider(classify.load_responses(_support.CLEAN_RESPONSES))
            bundle = run_full.run_full(
                doc, None, self.c, RUN_ID, TS,
                live=False,  # FILING switch, deliberately independent
                config=classifier_config.default_config(),
                provider=provider,
            )

            self.assertEqual(len(provider.asked), 2)  # the classifier did run
            self.assertEqual(before, hash_tree(survey))  # and moved nothing
            self.assertEqual(bundle["filing"].filed_files, set())
            for entry in bundle["audit_entries"]:
                self.assertEqual(entry["mode"], "dry_run")

    def test_audit_records_model_prompt_and_page_policy(self):
        config = classifier_config.default_config()
        result = run_read_path.run_read_path(
            _support.DOC_DIR, _support.RESPONSES, self.c, RUN_ID, TS, config=config,
        )
        entries = run_full.build_audit(
            result.render.audit_entries,
            run_full.filing_mod.FilingReport(mode="dry_run", halted=False),
            live=False,
            attribution=result.summary["attribution"],
        )
        self.assertTrue(entries)
        for entry in entries:
            recorded = entry["classifier"]
            self.assertEqual(recorded["model_id"], config.model.id)
            self.assertEqual(recorded["prompt_version"], config.prompt.version)
            self.assertEqual(recorded["page_policy"], config.pages.signature())
            self.assertEqual(recorded["mode"], "fixture")
            # The contract versions block is still there beside it.
            self.assertIn("taxonomy_version", entry["versions"])
            # No credential, ever.
            self.assertNotIn("api_key", json.dumps(recorded).lower())

    def test_fixture_audit_carries_no_classifier_block(self):
        # The pin: a fixture run's dry-run artifacts are what they always were.
        result = run_read_path.run_read_path(
            _support.DOC_DIR, _support.RESPONSES, self.c, RUN_ID, TS
        )
        for entry in result.render.audit_entries:
            self.assertNotIn("classifier", entry)

    def test_live_audit_carries_the_classifier_block(self):
        config = dataclasses.replace(classifier_config.default_config(), mode="live")
        result = run_read_path.run_read_path(
            _support.DOC_DIR, None, self.c, RUN_ID, TS,
            config=config, provider=FakeLiveProvider(canned()),
        )
        self.assertTrue(result.render.audit_entries)
        for entry in result.render.audit_entries:
            self.assertEqual(entry["classifier"]["model_id"], config.model.id)
            self.assertEqual(entry["classifier"]["prompt_version"], config.prompt.version)
            self.assertEqual(entry["classifier"]["page_policy"], config.pages.signature())

    def test_attribution_carries_no_sampling_parameter(self):
        blob = json.dumps(classifier_config.default_config().attribution()).lower()
        for banned in ("temperature", "top_p", "top_k", "budget_tokens"):
            self.assertNotIn(banned, blob)


if __name__ == "__main__":
    unittest.main()
