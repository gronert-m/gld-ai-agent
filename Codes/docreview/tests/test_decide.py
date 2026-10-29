"""Step 2.6 - the decision gate, including the per-type auto-file risk policy.

Certainty is three plain values and never a number: ``sure``, ``review``,
``not_applicable``. The gate weighs that against what a wrong choice COSTS for
the document type, which the taxonomy calls ``auto_file_risk``:

  * ``low``  - a wrong choice is a cheap rename inside the same folder, so
    ``review`` files anyway. This is the change that cuts human routing.
  * ``high`` - a wrong choice is costly and can silently corrupt a
    harmonization, so only ``sure`` files.
  * the ``unknown`` / ``unreadable`` hatches - never, at any certainty.

Every tier in this file is READ FROM THE CONTRACT. Nothing here retypes the
taxonomy, so moving a type between tiers is a contract edit and these tests
follow it rather than fighting it.
"""
from __future__ import annotations

import itertools
import unittest

import _support
_support.ensure_fixtures()

import decide
from assemble import CheckResult
from contracts import load_contracts
import run_read_path


PASSING = CheckResult(True, True, True)
FAILING = CheckResult(False, True, True)

CERTAINTIES = ["sure", "review", "not_applicable"]

# The three costly types, named in the owner decision. Kept here only so the
# tier assignment itself is asserted once (below); the gate tests read tiers
# from the contract.
EXPECTED_HIGH_RISK = {
    "questionnaire",
    "industry_classification_isic",
    "occupation_classification_isco",
}


def taxonomy_type_codes(contracts) -> list[str]:
    """Every type_code the taxonomy names, hatches included, read from the contract."""
    return list(contracts.type_codes())


class TestRiskTiersComeFromTheContract(unittest.TestCase):
    """The policy wiring itself: which types sit in which tier."""

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_only_the_three_costly_types_are_high_risk(self):
        high = {
            code for code in taxonomy_type_codes(self.c)
            if self.c.has_auto_file_risk(code) and self.c.auto_file_risk(code) == "high"
        }
        self.assertEqual(high, EXPECTED_HIGH_RISK)

    def test_every_other_filable_type_is_low_risk(self):
        for code in taxonomy_type_codes(self.c):
            if code in EXPECTED_HIGH_RISK or self.c.never_auto_file(code):
                continue
            with self.subTest(type_code=code):
                self.assertEqual(self.c.auto_file_risk(code), "low")

    def test_the_hatches_never_auto_file(self):
        self.assertTrue(self.c.never_auto_file("unknown"))
        self.assertTrue(self.c.never_auto_file("unreadable"))

    def test_the_other_hatch_is_low_risk_and_filable(self):
        # "other" is the readable-but-no-type hatch. It IS filable, at low risk:
        # the worst case is an Other-## number that wants renumbering.
        self.assertFalse(self.c.never_auto_file("other"))
        self.assertEqual(self.c.auto_file_risk("other"), "low")

    def test_no_numeric_confidence_survives_in_the_taxonomy(self):
        # The taxonomy is injected into the model prompt, so a leftover
        # "confidence: 0" here would show the model a number while the prompt
        # tells it never to use one. It used to sit on the unreadable hatch.
        self.assertNotIn("confidence", repr(self.c.raw["document_taxonomy"]))

    def test_the_unreadable_hatch_carries_the_word_not_a_number(self):
        hatches = {
            entry["type_code"]: entry
            for entry in self.c.raw["document_taxonomy"]["escape_hatches"]
        }
        self.assertEqual(hatches["unreadable"].get("certainty"), "not_applicable")


class TestCertaintyIsThreePlainValues(unittest.TestCase):
    """No number, no threshold, no leftover binary. Pinned at the contract."""

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()
        cls.field = cls.c.raw["ai_classifier_schema"]["properties"]["certainty"]

    def test_the_enum_is_exactly_the_three_values(self):
        self.assertEqual(self.field["enum"], CERTAINTIES)

    def test_the_retired_binary_value_is_gone(self):
        self.assertNotIn("unsure", repr(self.c.raw["ai_classifier_schema"]))

    def test_certainty_is_a_string_never_a_number(self):
        self.assertEqual(self.field["type"], "string")

    def test_the_gate_knows_the_same_three_values_and_no_more(self):
        # decide.py names each value once; the tiers it maps them onto come
        # from the contract. A fourth value would have to be added in both
        # places, which is the point.
        named = {decide.SURE, decide.REVIEW, decide.NOT_APPLICABLE}
        self.assertEqual(named, set(CERTAINTIES))

    def test_the_schema_has_no_confidence_property(self):
        properties = self.c.raw["ai_classifier_schema"]["properties"]
        self.assertNotIn("confidence", properties)


class TestGateTable(unittest.TestCase):
    """Every certainty x blocking x checks x tier combination, in one sweep."""

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()
        codes = cls.c.blocking_codes()
        cls.route_code = next(x for x in codes if cls.c.blocking_action(x) == "route_to_human_review")
        cls.block_code = next(x for x in codes if cls.c.blocking_action(x) == "block_batch")
        cls.low_type = "annual_report"
        cls.high_type = "questionnaire"
        # Sanity: the sweep below is only meaningful if these really are the
        # tiers the contract assigns.
        assert cls.c.auto_file_risk(cls.low_type) == "low"
        assert cls.c.auto_file_risk(cls.high_type) == "high"

    def gate(self, checks, per_file, certainty, type_code):
        return decide.decide(checks, per_file, certainty, type_code, self.c)

    def test_full_table(self):
        blocking_options = [[], [self.route_code], [self.block_code]]
        # tier -> the certainty values that clear it
        clears = {self.low_type: {"sure", "review"}, self.high_type: {"sure"}}
        types = [self.low_type, self.high_type, "unknown", "unreadable", None]
        for certainty, per_file, checks, type_code in itertools.product(
            CERTAINTIES, blocking_options, [PASSING, FAILING], types
        ):
            expected = (
                "auto_file"
                if (
                    checks.all_pass
                    and not per_file
                    and certainty in clears.get(type_code, frozenset())
                )
                else "needs_human"
            )
            with self.subTest(certainty=certainty, block=per_file,
                              passing=checks.all_pass, type_code=type_code):
                self.assertEqual(
                    self.gate(checks, per_file, certainty, type_code), expected
                )

    def test_every_filable_type_in_the_taxonomy_obeys_its_tier(self):
        # Not just the two representatives: sweep the whole taxonomy so a new
        # type cannot be added without landing in one of the two tiers.
        for code in taxonomy_type_codes(self.c):
            if self.c.never_auto_file(code):
                continue
            risk = self.c.auto_file_risk(code)
            files_on_review = risk == "low"
            with self.subTest(type_code=code, risk=risk):
                self.assertEqual(self.gate(PASSING, [], "sure", code), "auto_file")
                self.assertEqual(
                    self.gate(PASSING, [], "review", code),
                    "auto_file" if files_on_review else "needs_human",
                )
                self.assertEqual(
                    self.gate(PASSING, [], "not_applicable", code), "needs_human"
                )


class TestLowRiskFilesOnReview(unittest.TestCase):
    """The change that cuts human routing: cheap mistakes do not buy a person."""

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_low_risk_review_with_clean_checks_auto_files(self):
        self.assertEqual(
            decide.decide(PASSING, [], "review", "annual_report", self.c), "auto_file"
        )

    def test_low_risk_sure_auto_files(self):
        self.assertEqual(
            decide.decide(PASSING, [], "sure", "annual_report", self.c), "auto_file"
        )

    def test_the_other_hatch_files_on_review_too(self):
        self.assertEqual(
            decide.decide(PASSING, [], "review", "other", self.c), "auto_file"
        )

    def test_a_low_risk_review_still_needs_a_passing_check(self):
        # Deterministic code could not build a name it trusts, so the risk tier
        # never gets a say.
        self.assertEqual(
            decide.decide(FAILING, [], "review", "annual_report", self.c), "needs_human"
        )


class TestHighRiskDemandsSure(unittest.TestCase):
    """A misfiled instrument goes invisible; a wrong ISIC/ISCO token corrupts."""

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_questionnaire_on_review_goes_to_a_human(self):
        self.assertEqual(
            decide.decide(PASSING, [], "review", "questionnaire", self.c), "needs_human"
        )

    def test_questionnaire_on_sure_auto_files(self):
        self.assertEqual(
            decide.decide(PASSING, [], "sure", "questionnaire", self.c), "auto_file"
        )

    def test_isic_and_isco_on_review_go_to_a_human(self):
        for code in ("industry_classification_isic", "occupation_classification_isco"):
            with self.subTest(type_code=code):
                self.assertEqual(
                    decide.decide(PASSING, [], "review", code, self.c), "needs_human"
                )
                self.assertEqual(
                    decide.decide(PASSING, [], "sure", code, self.c), "auto_file"
                )

    def test_the_untyped_siblings_are_low_risk_and_file_on_review(self):
        # industry_classification_other / occupation_classification_other carry
        # no version token to get wrong, so they sit in the cheap tier.
        for code in ("industry_classification_other", "occupation_classification_other"):
            with self.subTest(type_code=code):
                self.assertEqual(
                    decide.decide(PASSING, [], "review", code, self.c), "auto_file"
                )


class TestNotApplicableIsAlwaysAPerson(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_not_applicable_needs_human_even_at_low_risk(self):
        self.assertEqual(
            decide.decide(PASSING, [], "not_applicable", "annual_report", self.c),
            "needs_human",
        )

    def test_not_applicable_needs_human_for_every_filable_type(self):
        for code in taxonomy_type_codes(self.c):
            if self.c.never_auto_file(code):
                continue
            with self.subTest(type_code=code):
                self.assertEqual(
                    decide.decide(PASSING, [], "not_applicable", code, self.c),
                    "needs_human",
                )


class TestBlockingOverridesEverything(unittest.TestCase):
    """A hard stop is a hard stop: it beats certainty and risk both."""

    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()
        codes = cls.c.blocking_codes()
        cls.route_code = next(x for x in codes if cls.c.blocking_action(x) == "route_to_human_review")
        cls.block_code = next(x for x in codes if cls.c.blocking_action(x) == "block_batch")

    def test_a_blocking_code_beats_low_risk_and_sure(self):
        self.assertEqual(
            decide.decide(PASSING, [self.route_code], "sure", "annual_report", self.c),
            "needs_human",
        )

    def test_a_blocking_code_beats_low_risk_and_review(self):
        self.assertEqual(
            decide.decide(PASSING, [self.block_code], "review", "annual_report", self.c),
            "needs_human",
        )

    def test_every_blocking_code_in_the_contract_stops_a_low_risk_sure(self):
        for code in self.c.blocking_codes():
            with self.subTest(code=code):
                self.assertEqual(
                    decide.decide(PASSING, [code], "sure", "annual_report", self.c),
                    "needs_human",
                )


class TestHatchesNeverFile(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_unknown_never_files_at_any_certainty(self):
        for certainty in CERTAINTIES:
            with self.subTest(certainty=certainty):
                self.assertEqual(
                    decide.decide(PASSING, [], certainty, "unknown", self.c), "needs_human"
                )

    def test_unreadable_never_files_at_any_certainty(self):
        for certainty in CERTAINTIES:
            with self.subTest(certainty=certainty):
                self.assertEqual(
                    decide.decide(PASSING, [], certainty, "unreadable", self.c),
                    "needs_human",
                )


class TestUnrecognisedNeverMeansFiled(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.c = load_contracts()

    def test_none_check_result_needs_human(self):
        self.assertEqual(
            decide.decide(None, [], "sure", "annual_report", self.c), "needs_human"
        )

    def test_a_none_type_code_needs_human(self):
        self.assertEqual(decide.decide(PASSING, [], "sure", None, self.c), "needs_human")

    def test_a_type_the_taxonomy_does_not_know_needs_human(self):
        self.assertEqual(
            decide.decide(PASSING, [], "sure", "not_a_real_type", self.c), "needs_human"
        )

    def test_an_unknown_certainty_value_needs_human(self):
        # Including the retired binary value: "unsure" is not a certainty any
        # more, and an old answer carrying it must not slip through as filable.
        for certainty in ("unsure", "", "SURE", "0.9", "maybe", None):
            with self.subTest(certainty=certainty):
                self.assertEqual(
                    decide.decide(PASSING, [], certainty, "annual_report", self.c),
                    "needs_human",
                )

    def test_no_numeric_confidence_is_ever_accepted(self):
        for certainty in (1, 0, 0.99, True):
            with self.subTest(certainty=certainty):
                self.assertEqual(
                    decide.decide(PASSING, [], certainty, "annual_report", self.c),
                    "needs_human",
                )


class TestBatchStatus(unittest.TestCase):
    def test_batch_status(self):
        class B:
            halt = True
        self.assertEqual(decide.batch_status(B()), "halt")
        B.halt = False
        self.assertEqual(decide.batch_status(B()), "continue")


class TestConfidentButWrongStaysAutoFile(unittest.TestCase):
    def test_trap_keeps_auto_file_even_when_batch_halts(self):
        # CHANGED (2026-10-27, check audit): cases 7 and 8 halted the batch.
        # They hold only their own files now (route_to_human_review), so
        # the batch does not halt. The trap row is auto_file as before.
        c = load_contracts()
        result = run_read_path.run_read_path(
            _support.DOC_DIR, _support.RESPONSES, c, "TEST", "1970-01-01T00:00:00Z",
        )
        self.assertFalse(result.blocking.halt)
        row = next(r for r in result.rows if r["original_filename"] == "confident_but_wrong.pdf")
        self.assertEqual(row["recommended_action"], "auto_file")
        self.assertEqual(row["blocking_conditions"], [])


if __name__ == "__main__":
    unittest.main()
