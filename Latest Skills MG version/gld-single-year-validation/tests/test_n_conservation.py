"""W2-B. Rows that disappear between Step 1 and Step 5 must become visible, not block.

Step 5 was handed one thing: the harmonized dataset. It could therefore only ever compare
the data against itself, and a file that lost two thirds of its rows in the Stata is
internally consistent -- every rate band, every cross-tabulation, every weighted share still
lands where it should. The source row count has existed all along at ``units[].source.n_obs``
in the Step 1 source-data schema, written from the real dataframe and already hash-pinned as
a Step 3 input; nothing read it. This check reads it.

FLAG ONLY, and the tests below are written to hold that line from both sides:

* a large unexplained drop produces exactly one finding and the run still advances (the
  disposition proof);
* the ordinary multi-unit survey -- a person file beside a household file, the shape most
  real labour-force surveys have -- produces NO finding, because the naive implementations
  (compare against the sum, or against every unit) would false-flag it;
* every missing or unusable upstream artifact degrades to ``not_applicable``, which is what
  keeps every pre-existing test in this directory green: the default fixture root has no
  ``Work/`` folder at all.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import pandas as pd

import support_survey as S

from gld_validation.checks_conservation import SHRINK_NOTICE_RATIO


class ConservationRunTests(unittest.TestCase):
    """Executed runs of the real entry point, end to end."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)
        S.no_network(self)

    def _root(self, units=None, weights=None):
        """A 14-row survey root, optionally carrying a Step 1 source-data schema."""
        root = S.survey_root(self.base, weights if weights is not None else [100.0] * 14)
        if units is not None:
            S.with_source_schema(root, units)
        return root

    def _run(self, units=None):
        summary = S.run_validation(self._root(units))
        return summary, S.record(summary, "source_n_conservation")

    def _conservation_findings(self, summary):
        found = S.findings(summary)
        if found.empty:
            return found
        return found[found["block"] == "6. N conservation"]

    # -- degradation ------------------------------------------------------------------

    def test_a_survey_root_with_no_work_folder_is_not_applicable(self) -> None:
        """The default fixture, and every standalone Step 5 run. This is why 39 tests stayed green."""
        summary, row = self._run()
        self.assertEqual(row["status"], "not_applicable")
        self.assertEqual(row["finding_count"], 0)
        self.assertTrue(self._conservation_findings(summary).empty)
        self.assertTrue(summary["advance_to_step_6"])

    def test_a_schema_whose_units_record_no_usable_count_is_not_applicable(self) -> None:
        """``n_obs: 0`` is the contract's own placeholder. Counting it as real would invent a drop."""
        summary, row = self._run([S.source_unit("person", n_obs=0)])
        self.assertEqual(row["status"], "not_applicable")
        self.assertTrue(self._conservation_findings(summary).empty)
        self.assertTrue(summary["advance_to_step_6"])

    def test_an_unparseable_schema_degrades_instead_of_crashing(self) -> None:
        root = self._root([S.source_unit("person", n_obs=14)])
        schema = next((root / "Work" / "1 - Metadata Comparison").glob("*_source_data_schema.json"))
        schema.write_text("{ this is not json", encoding="utf-8")
        summary = S.run_validation(root)
        row = S.record(summary, "source_n_conservation")
        self.assertEqual(row["status"], "not_applicable", "a bad artifact is not a verdict")
        self.assertFalse(summary["execution_failed"], "degradation must not read as a crash")
        self.assertTrue(summary["advance_to_step_6"])

    def test_two_candidate_schemas_are_an_ambiguity_not_a_verdict(self) -> None:
        root = self._root([S.source_unit("person", n_obs=1000)])
        S.with_source_schema(root, [S.source_unit("person", n_obs=1000)], name="OTHER")
        summary = S.run_validation(root)
        self.assertEqual(S.record(summary, "source_n_conservation")["status"], "not_applicable")
        self.assertTrue(summary["advance_to_step_6"])

    # -- the legitimate cases that must NOT flag --------------------------------------

    def test_the_harmonized_n_equal_to_a_unit_count_passes(self) -> None:
        summary, row = self._run([S.source_unit("person", n_obs=14)])
        self.assertEqual(row["status"], "passed")
        self.assertTrue(self._conservation_findings(summary).empty)

    def test_a_person_file_beside_a_household_file_does_not_false_flag(self) -> None:
        """The ordinary real survey. Comparing against the SUM would report a phantom drop."""
        summary, row = self._run([
            S.source_unit("person", n_obs=14),
            S.source_unit("household", n_obs=5),
        ])
        self.assertEqual(row["status"], "passed", row["message"])
        self.assertTrue(self._conservation_findings(summary).empty)
        self.assertTrue(summary["advance_to_step_6"])

    def test_quarter_stacking_that_sums_to_the_harmonized_n_passes(self) -> None:
        """Four quarterly files stacked into one year legitimately GAINS rows over any one file."""
        summary, row = self._run([
            S.source_unit("q1", n_obs=3), S.source_unit("q2", n_obs=3),
            S.source_unit("q3", n_obs=4), S.source_unit("q4", n_obs=4),
        ])
        self.assertEqual(row["status"], "passed", row["message"])
        self.assertTrue(self._conservation_findings(summary).empty)

    def test_a_shortfall_under_the_notice_threshold_is_not_called_a_disappearance(self) -> None:
        """14 of 14 is a match; the threshold itself is asserted directly in the unit tests below."""
        self.assertGreater(SHRINK_NOTICE_RATIO, 0.0)
        summary, row = self._run([S.source_unit("person", n_obs=14)])
        self.assertEqual(row["status"], "passed")

    # -- the case this check exists for -----------------------------------------------

    def test_a_large_unexplained_drop_flags_and_the_run_still_advances(self) -> None:
        """THE DISPOSITION PROOF. 986 of 1000 rows gone: reported, named, and NOT blocked."""
        summary, row = self._run([S.source_unit("person", n_obs=1000)])
        self.assertEqual(row["status"], "flagged")
        self.assertEqual(row["finding_count"], 1)
        self.assertFalse(bool(row["content_block"]), "W2-B must never carry the blocking opt-in")

        found = self._conservation_findings(summary)
        self.assertEqual(len(found), 1)
        finding = found.iloc[0]
        self.assertEqual(finding["check_id"], "n_conservation_shrunk")
        self.assertIn("14", str(finding["message"]))
        self.assertIn("1000", str(finding["message"]))
        self.assertIn("986", str(finding["message"]), "the difference must be stated, not implied")

        self.assertFalse(summary["execution_failed"])
        self.assertFalse(summary["content_block"])
        self.assertEqual(summary["content_blocking_checks"], [])
        self.assertTrue(summary["advance_to_step_6"], "FLAG ONLY: a drop must not stop the run")
        self.assertEqual(summary["status"], "completed_with_findings")

    def test_the_flagged_run_exits_zero_from_the_command_line(self) -> None:
        """The pipeline reads the exit code, not the summary. FLAG ONLY has to survive that."""
        result = S.run_cli(self._root([S.source_unit("person", n_obs=1000)]))
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_the_finding_enumerates_every_unit_and_picks_none_as_authoritative(self) -> None:
        summary, row = self._run([
            S.source_unit("person", n_obs=1000),
            S.source_unit("household", n_obs=250),
            S.source_unit("dwelling", n_obs=240),
        ])
        self.assertEqual(row["status"], "flagged")
        finding = self._conservation_findings(summary).iloc[0]
        for unit_id, n_obs in (("person", 1000), ("household", 250), ("dwelling", 240)):
            self.assertIn(unit_id, str(finding["message"]))
            self.assertIn(str(n_obs), str(finding["message"]))
        self.assertIn("person.dta", str(finding["message"]))
        self.assertTrue(summary["advance_to_step_6"])

    def test_a_harmonized_n_larger_than_everything_recorded_is_unmatched(self) -> None:
        """Rows appearing from nowhere is the other half of conservation, and it is not a shrink."""
        summary, row = self._run([S.source_unit("person", n_obs=10)])
        self.assertEqual(row["status"], "flagged")
        finding = self._conservation_findings(summary).iloc[0]
        self.assertEqual(finding["check_id"], "n_conservation_unmatched")
        self.assertIn("+4", str(finding["message"]))
        self.assertTrue(summary["advance_to_step_6"])

    def test_exactly_one_finding_is_emitted_for_one_fact(self) -> None:
        """A material shortfall is arithmetically always also unmatched. Report it once."""
        summary, _ = self._run([
            S.source_unit("person", n_obs=1000),
            S.source_unit("household", n_obs=250),
        ])
        found = self._conservation_findings(summary)
        self.assertEqual(len(found), 1)
        self.assertEqual(set(found["check_id"]), {"n_conservation_shrunk"})


class ConservationUnitTests(unittest.TestCase):
    """The comparison itself, without the cost of a full run."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)

    def _call(self, units, rows: int = 14):
        """Call the check directly, so the harmonized N is not capped by the 14-row fixture."""
        from gld_validation import checks_conservation

        root = self.base / "TST_2025_DEMO"
        root.mkdir(parents=True, exist_ok=True)
        S.with_source_schema(root, units)
        checks_conservation.reset_check_events()
        issues = checks_conservation.run_conservation_checks(
            pd.DataFrame({"age": [30] * rows}), root, {}, []
        )
        return issues, checks_conservation.get_check_events()

    def test_the_notice_threshold_is_a_named_constant_and_a_notice_not_a_block(self) -> None:
        self.assertEqual(SHRINK_NOTICE_RATIO, 0.02)

    def test_a_shortfall_under_the_notice_threshold_is_unmatched_not_a_disappearance(self) -> None:
        """990 of 1000 is 1% short: reported, but not called rows leaving the data."""
        issues, _ = self._call([S.source_unit("person", n_obs=1000)], rows=990)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].check_id, "n_conservation_unmatched")

    def test_a_shortfall_over_the_notice_threshold_is_a_disappearance(self) -> None:
        """970 of 1000 is 3% short. Same fixture, one threshold apart."""
        issues, _ = self._call([S.source_unit("person", n_obs=1000)], rows=970)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].check_id, "n_conservation_shrunk")

    def test_a_unit_with_a_boolean_or_missing_count_is_excluded_and_said_so(self) -> None:
        issues, events = self._call([
            S.source_unit("person", n_obs=1000),
            S.source_unit("household", source={"kind": "data", "format": "dta"}),
            S.source_unit("flagged_unit", source={"kind": "data", "n_obs": True}),
        ])
        self.assertEqual(len(issues), 1)
        self.assertIn("2 further unit(s)", issues[0].context_notes)
        self.assertIn("excluded", issues[0].context_notes)
        self.assertNotIn("household", issues[0].message)
        self.assertNotIn("flagged_unit", issues[0].message)
        self.assertEqual(events, [], "a check that produced a finding declares no status")

    def test_the_finding_carries_the_machine_readable_inventory(self) -> None:
        issues, _ = self._call([
            S.source_unit("person", n_obs=1000),
            S.source_unit("household", n_obs=250),
        ])
        finding = issues[0]
        self.assertEqual(finding.observed["harmonized_n"], 14)
        self.assertEqual(finding.observed["closest_unit"], "household")
        self.assertEqual(finding.observed["closest_unit_n_obs"], 250)
        self.assertEqual(finding.observed["difference"], -236)
        self.assertEqual(
            [row["unit_id"] for row in finding.expected], ["person", "household"],
            "every unit is carried, in schema order",
        )
        self.assertEqual(finding.denominator, 14)

    def test_ties_are_broken_by_schema_order_so_the_output_is_deterministic(self) -> None:
        issues, _ = self._call([
            S.source_unit("first", n_obs=100),
            S.source_unit("second", n_obs=100),
        ])
        self.assertEqual(issues[0].observed["closest_unit"], "first")

    def test_an_empty_harmonized_file_is_a_total_disappearance_not_a_crash(self) -> None:
        issues, _ = self._call([S.source_unit("person", n_obs=1000)], rows=0)
        self.assertEqual(len(issues), 1)
        self.assertEqual(issues[0].check_id, "n_conservation_shrunk")
        self.assertEqual(issues[0].observed["harmonized_n"], 0)

    def test_a_missing_schema_declares_not_applicable_rather_than_returning_silently(self) -> None:
        from gld_validation import checks_conservation

        root = self.base / "NO_WORK_FOLDER"
        root.mkdir(parents=True, exist_ok=True)
        checks_conservation.reset_check_events()
        issues = checks_conservation.run_conservation_checks(
            pd.DataFrame({"age": [30] * 14}), root, {}, []
        )
        self.assertEqual(issues, [])
        self.assertEqual(
            checks_conservation.get_check_events(),
            [{"check_id": "source_n_conservation", "status": "not_applicable"}],
            "without this the ledger would record 'passed' for a check that never ran",
        )


if __name__ == "__main__":
    unittest.main()
