"""S1, Wave 2b: three things the ledger must stop lying about, plus the .dta fixture.

A ledger row that reads ``passed`` when the check's body never executed is worse than no
ledger: it is a positive claim that something was verified. Two rows were doing exactly
that, for two different reasons, and this file pins both fixes.

  C2   ``hours_over_168`` -- the rule declares ``requires_any: [whours, whours_year]``
       while its body needs BOTH halves of a pair, so a survey with ``whours`` and no
       ``whours_2`` read ``passed`` on a test that never ran. DECLARED CONTRACT CHANGE D2.
  W2-E ``missingness_profile`` -- registered ahead of its module and held honest by the
       runner's ``PENDING_MODULES`` pin. Unpinning is TWO moves; this file proves both
       landed, including that the crash channel arrived with the registration.

The third part is the fixture agent E's whole task depends on: every other fixture in this
suite is CSV, so a ``.dta`` carrying real Stata extended missing codes has to be built
here, and the recipe has to be proven rather than assumed.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import pandas as pd

import support_survey as S

from gld_validation import checks_contract, checks_missingness


class HoursLedgerTruthTests(unittest.TestCase):
    """C2 / D2. ``hours_over_168`` must not claim to have run when it did not."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)

    def _run(self, **columns) -> dict:
        return S.run_validation(
            S.survey_root_with(self.base, S.frame_with(S.USABLE_WEIGHTS, **columns))
        )

    def test_whours_without_its_partner_reads_not_applicable_not_passed(self) -> None:
        """THE C2 PROOF. This row read ``passed`` before Wave 2b and the body never ran.

        The rule is applicable -- ``whours`` is present, which is all its ``requires_any``
        asks -- and it produced no finding, so ``build_check_ledger`` fell through to
        ``passed``. The pair loop in ``checks_contract`` needs ``whours_2`` as well, and
        this survey has none, so nothing was ever compared against 168.
        """
        summary = self._run(whours=40)
        row = S.record(summary, "hours_over_168")
        self.assertEqual(row["status"], "not_applicable")
        self.assertNotEqual(row["status"], "passed")
        # It is a status correction, not a new finding and not a new blocker.
        self.assertEqual(int(row["finding_count"]), 0)
        self.assertFalse(bool(row["content_block"]))
        self.assertTrue(summary["advance_to_step_6"])
        self.assertFalse(summary["content_block"])

    def test_the_annual_column_alone_is_equally_not_applicable(self) -> None:
        """``whours_year`` is the other half of the same ``requires_any``; same defect."""
        self.assertEqual(
            S.record(self._run(whours_year=38), "hours_over_168")["status"], "not_applicable"
        )

    def test_a_complete_pair_lets_the_body_speak_and_still_flags(self) -> None:
        """The other side of D2: where the body DOES run, nothing changed.

        200 combined hours is impossible and must still reach the findings table. A
        declared status must never pre-empt a real finding -- ``status_overrides`` is
        consulted only after findings and crashes are ruled out.
        """
        summary = self._run(whours=120, whours_2=80)
        row = S.record(summary, "hours_over_168")
        self.assertEqual(row["status"], "flagged")
        self.assertEqual(int(row["finding_count"]), 1)
        found = S.findings(summary)
        self.assertEqual(len(found[found["check_id"] == "hours_over_168"]), 1)

    def test_a_complete_pair_within_168_still_reads_passed(self) -> None:
        """``passed`` is still available, and now it means the body ran and found nothing."""
        self.assertEqual(
            S.record(self._run(whours=40, whours_2=8), "hours_over_168")["status"], "passed"
        )

    def test_one_complete_pair_is_enough_to_silence_the_declaration(self) -> None:
        """Weekly pair complete, annual pair not: the body ran, so nothing is declared.

        Recording ``not_applicable`` here would overwrite a real ``passed`` from an
        executed comparison, which is the same class of lie in the other direction.
        """
        summary = self._run(whours=40, whours_2=8, whours_year=38)
        self.assertEqual(S.record(summary, "hours_over_168")["status"], "passed")

    def test_no_hours_column_at_all_is_not_applicable_by_columns_alone(self) -> None:
        """The pre-existing column-based path still works and is not double-declared."""
        summary = self._run()
        self.assertEqual(S.record(summary, "hours_over_168")["status"], "not_applicable")

    def test_the_declaration_is_recorded_exactly_once(self) -> None:
        checks_contract.reset_check_events()
        checks_contract.run_contract_checks(S.frame_with(S.USABLE_WEIGHTS, whours=40), {})
        self.assertEqual(
            checks_contract.get_check_events(),
            [{"check_id": "hours_over_168", "status": "not_applicable"}],
        )

    def test_the_body_was_not_widened_because_another_shipped_rule_covers_it(self) -> None:
        """Why ``not_applicable`` and not "test whours alone".

        Widening the body would change what a shipped rule means and would newly flag
        surveys. It is also unnecessary: ``hours_extreme_tail`` already watches the
        single-column case at 112 hours, which is stricter than 168. 150 hours on
        ``whours`` alone is caught -- by that rule, not by this one. The 150 sits on
        ``PEOPLE[2]``, the first record with ``lstatus == 1``, because that rule's universe
        is the employed.
        """
        hours = [40.0] * len(S.PEOPLE)
        hours[2] = 150.0
        summary = self._run(whours=hours)
        self.assertEqual(S.record(summary, "hours_over_168")["status"], "not_applicable")
        found = S.findings(summary)
        self.assertEqual(len(found[found["check_id"] == "hours_extreme_tail"]), 1)


class MissingnessUnpinTests(unittest.TestCase):
    """W2-E's foundation: the pin is gone and the module declares its own status."""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)

    def _summary(self) -> dict:
        return S.run_validation(S.survey_root_with(self.base, S.frame(S.USABLE_WEIGHTS)))

    def test_the_pin_is_empty_and_the_constant_survives(self) -> None:
        """Deleting the entry is only half the move; the constant stays as the pattern.

        ``PENDING_MODULES`` is how the NEXT rule registered ahead of its module stays
        honest. Emptying it is not the same as removing it, and a future reader needs the
        docstring that says unpinning takes two moves, so both are asserted here.
        """
        import run_single_year_validation as runner

        self.assertEqual(runner.PENDING_MODULES, {})
        source = Path(runner.__file__).read_text(encoding="utf-8")
        self.assertIn("PENDING_MODULES", source)
        self.assertIn("TWO moves", source)
        self.assertIn(("missingness", checks_missingness, "run_missingness_checks"), runner.OUTPUT_SIDE_FAMILIES)

    def test_the_row_reads_passed_on_a_csv_root_and_the_channel_is_still_live(self) -> None:
        """THE UNPIN PROOF, corrected against the shipped body.

        DECLARED CONTRACT CHANGE D5 (Wave 2b, integration). This test was authored against
        the STUB, which declared ``not_applicable`` unconditionally. The shipped W2-E body
        declares only when it could not run. On a CSV root the profile -- the check's
        primary deliverable -- IS built, and a CSV cannot carry extended missing codes at
        all, so there is nothing the scan could have missed. ``passed`` is the true answer
        and ``not_applicable`` ("Required harmonized inputs are not available",
        results.py:127) would be false with the profile sitting in the work folder.

        The invariant the original assertion was protecting is that the DECLARATION
        CHANNEL is live -- without it, the unpinned rule would read ``passed`` even when
        the module could not run. That is asserted here directly, on the module, so it
        cannot be lost while the CSV answer changes.
        """
        row = S.record(self._summary(), "missingness_profile")
        self.assertEqual(row["status"], "passed")

        checks_missingness.reset_check_events()
        checks_missingness.run_missingness_checks(pd.DataFrame(), self.base, {}, [])
        self.assertEqual(
            checks_missingness.get_check_events(),
            [{"check_id": "missingness_profile", "status": "not_applicable"}],
        )

    def test_the_crash_channel_arrived_with_the_registration(self) -> None:
        """The other half of joining ``OUTPUT_SIDE_FAMILIES``: a bug in agent E's module
        now sets ``execution_failed`` and blocks the run. That is correct design and it is
        the largest blast radius of any flag-only check in the wave, so it is asserted
        rather than assumed."""
        with patch.object(checks_missingness, "run_missingness_checks", side_effect=RuntimeError("boom")):
            summary = self._summary()
        row = S.record(summary, "missingness_profile")
        self.assertEqual(row["status"], "failed")
        self.assertIn("RuntimeError", str(row["message"]))
        self.assertTrue(summary["execution_failed"])
        self.assertFalse(summary["advance_to_step_6"])
        # A crash is an EXECUTION failure, never a content block. The two channels stay
        # separate; that separation is Wave 1's whole point.
        self.assertFalse(summary["content_block"])

    def test_the_stub_carries_the_full_module_contract_for_agent_e(self) -> None:
        for name in ("CHECK_ID", "FINDING_IDS", "BLOCK", "EVENTS", "reset_check_events", "get_check_events"):
            self.assertTrue(hasattr(checks_missingness, name), name)
        self.assertEqual(checks_missingness.CHECK_ID, "missingness_profile")
        self.assertIn("io.py", checks_missingness.__doc__ or "")

    def test_an_input_contract_failure_still_marks_the_family_not_executed(self) -> None:
        """The pre-seed list already named ``missingness``; registration must not lose it."""
        root = self.base / "TST_2025_EMPTY"
        (root / "Data" / "Harmonized").mkdir(parents=True)
        summary = S.run_validation(root)
        self.assertEqual(S.record(summary, "missingness_profile")["status"], "failed")


class StataExtendedMissingFixtureTests(unittest.TestCase):
    """The measured recipe, proven both ways. This is agent E's foundation.

    pandas cannot write ``.a`` -- an int8 array holding 102 is upcast to int16 and the
    marker is destroyed. Writing in-range sentinels and patching the bytes at exact
    per-column offsets does work, and the two reads it round-trips to are precisely the
    two W2-E has to tell apart.
    """

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.base = Path(self.directory.name)

    def test_pandas_alone_cannot_write_an_extended_missing_and_that_is_why_this_exists(self) -> None:
        import numpy as np

        naive = pd.DataFrame({"x": np.array([1, 2, 3], dtype=np.int8)})
        naive.loc[0, "x"] = 102  # ``.a``'s byte code, written the obvious way
        path = self.base / "naive.dta"
        naive.to_stata(path, write_index=False, version=118)
        back = pd.read_stata(path, convert_categoricals=False, convert_missing=True)
        # It came back as the NUMBER 102, not as a missing value. The marker is gone.
        self.assertEqual(int(back["x"].iloc[0]), 102)
        self.assertFalse(hasattr(back["x"].iloc[0], "string"))

    def test_the_recipe_round_trips_both_ways(self) -> None:
        """THE FIXTURE PROOF.

        ``convert_missing=False`` is the SHIPPED read (``io.read_harmonized_data``): every
        code collapses to one indistinguishable ``NaN``, which is exactly the defect W2-E
        reports. ``convert_missing=True`` is the scoped second read that can still tell
        ``.a`` from ``.b``.
        """
        path = self.base / "codes.dta"
        census = S.dta_with_extended_missing(
            path,
            {"educy": [1, 2, ".a", ".b", ".a", None, 7]},
            extra=pd.DataFrame({"weight": [1.0, 2.0, 3.0, 4.0, 5.0, 6.0, 7.0], "who": list("abcdefg")}),
        )
        self.assertEqual(census["educy"], {".a": 2, ".b": 1, ".": 1})

        shipped = pd.read_stata(path, convert_categoricals=False)
        self.assertEqual(shipped["educy"].dtype, "float64")
        self.assertEqual(int(shipped["educy"].isna().sum()), 4)
        self.assertEqual([v for v in shipped["educy"] if v == v], [1.0, 2.0, 7.0])

        scoped = pd.read_stata(path, convert_categoricals=False, convert_missing=True)
        self.assertEqual(scoped["educy"].dtype, "object")
        codes = [getattr(v, "string", None) for v in scoped["educy"]]
        self.assertEqual(codes, [None, None, ".a", ".b", ".a", ".", None])

    def test_the_patch_does_not_corrupt_neighbouring_columns(self) -> None:
        """Offsets come from the file's ``<variable_types>`` block, not from a byte scan.

        A blind scan for the sentinel value would rewrite any float or string byte that
        happened to equal it. The float payloads below are chosen to contain such bytes.
        """
        path = self.base / "neighbours.dta"
        floats = [99.0, 100.0, 98.5, 0.0]
        strings = ["cc", "dd", "b", "aa"]
        S.dta_with_extended_missing(
            path,
            {"a": [".a", 1, ".b", 2], "b": [5, 6, 7, 8]},
            extra=pd.DataFrame({"f": floats, "s": strings}),
        )
        back = pd.read_stata(path, convert_categoricals=False)
        self.assertEqual(list(back["b"]), [5, 6, 7, 8])
        self.assertEqual(list(back["f"]), floats)
        self.assertEqual(list(back["s"]), strings)

    def test_a_value_above_the_byte_range_raises_instead_of_silently_upcasting(self) -> None:
        with self.assertRaises(ValueError) as raised:
            S.dta_with_extended_missing(self.base / "bad.dta", {"x": [1, 200]})
        self.assertIn("int16", str(raised.exception))

    def test_a_dta_survey_root_runs_end_to_end_and_degrades_gracefully(self) -> None:
        """The whole suite is CSV, so this is the first .dta the validator has ever read.

        The extended-missing codes are invisible to it -- by design, because ``io.py`` is
        not changing -- and the run must be otherwise unremarkable: no crash, no block.
        """
        root = S.survey_root_dta(
            self.base,
            S.frame(S.USABLE_WEIGHTS),
            extended_missing={"educy": [".a", ".b"] + [8] * 12},
        )
        summary = S.run_validation(root)
        self.assertFalse(summary["execution_failed"], summary.get("execution_failures"))
        self.assertFalse(summary["content_block"])
        self.assertTrue(summary["advance_to_step_6"])
        read_back = pd.read_stata(
            next((root / "Data" / "Harmonized").iterdir()), convert_categoricals=False
        )
        self.assertEqual(int(read_back["educy"].isna().sum()), 2)

    def test_survey_root_dta_writes_exactly_one_harmonized_file(self) -> None:
        root = S.survey_root_dta(self.base, S.frame(S.USABLE_WEIGHTS))
        files = list((root / "Data" / "Harmonized").iterdir())
        self.assertEqual([p.suffix for p in files], [".dta"])


class UniverseFrameFixtureTests(unittest.TestCase):
    """``frame_with_universe`` builds C1's three cases without touching ``PEOPLE``."""

    def test_a_populated_gate_with_an_empty_target(self) -> None:
        built = S.frame_with_universe("migrated_binary", 0, empty_targets=["migrated_ref_time"])
        self.assertEqual(len(built), len(S.PEOPLE))
        self.assertEqual(int(built["migrated_binary"].notna().sum()), len(S.PEOPLE))
        self.assertEqual(int(built["migrated_ref_time"].notna().sum()), 0)
        self.assertEqual(int(built["migrated_binary"].eq(1).sum()), 0)

    def test_a_gate_with_one_qualifying_record(self) -> None:
        built = S.frame_with_universe(
            "migrated_binary", [1] + [0] * (len(S.PEOPLE) - 1), empty_targets=["migrated_ref_time"]
        )
        self.assertEqual(int(built["migrated_binary"].eq(1).sum()), 1)

    def test_an_unpopulated_gate(self) -> None:
        """The anti-forgery case: the gate column exists and carries nothing."""
        built = S.frame_with_universe("migrated_binary", None, empty_targets=["migrated_ref_time"])
        self.assertIn("migrated_binary", built.columns)
        self.assertEqual(int(built["migrated_binary"].notna().sum()), 0)

    def test_the_default_weight_does_not_block_the_run(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            summary = S.run_validation(S.survey_root_with(
                base, S.frame_with_universe("migrated_binary", 0, empty_targets=["migrated_ref_time"])
            ))
            self.assertFalse(summary["content_block"], summary["content_blocking_checks"])


if __name__ == "__main__":
    unittest.main()
