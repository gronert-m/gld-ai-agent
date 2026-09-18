"""Tests for the rule about what a key column may be.

The rule is the safety boundary of the whole assembly step, so it is
tested in BOTH directions. A rule that refuses everything is as useless
as a rule that allows everything: it would stop a real survey from ever
finding its keys, and a person would turn it off.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import key_columns as kc  # noqa: E402


class TestTheAllowedColumns(unittest.TestCase):
    """The direction that must not block correct work."""

    def allow(self, name, label=""):
        found = kc.decide(name, label)
        self.assertTrue(found.allowed, f"{name} was refused: {found.reason}")
        return found

    def test_the_plain_english_names_are_allowed(self):
        for name, role in (("psu", kc.SAMPLING_UNIT),
                           ("cluster", kc.SAMPLING_UNIT),
                           ("strata", kc.STRATUM),
                           ("region", kc.GEOGRAPHY),
                           ("district", kc.GEOGRAPHY),
                           ("hhid", kc.HOUSEHOLD),
                           ("household_id", kc.HOUSEHOLD),
                           ("interview_no", kc.INTERVIEW),
                           ("visit", kc.VISIT),
                           ("round", kc.VISIT),
                           ("month", kc.PERIOD),
                           ("quarter", kc.PERIOD),
                           ("line_no", kc.PERSON_LINE),
                           ("pid", kc.PERSON_LINE)):
            with self.subTest(name=name):
                self.assertEqual(role, self.allow(name).role)

    def test_a_survey_that_uses_local_words_still_finds_its_keys(self):
        """The words a real delivery uses. A rule that only reads
        ``hhid`` and ``psu`` refuses every one of these, the agent has
        no candidate left, and the step produces nothing on a survey
        whose keys are perfectly clear to a person."""
        for name, role in (("hhno", kc.HOUSEHOLD),
                           ("fsu_no", kc.SAMPLING_UNIT),
                           ("seg_no", kc.SAMPLING_UNIT),
                           ("sl_no", kc.INTERVIEW),
                           ("q1_2024", kc.PERIOD)):
            with self.subTest(name=name):
                self.assertEqual(role, self.allow(name).role)

    def test_an_opaque_name_is_read_from_its_label(self):
        """``v01`` says nothing. Its label says everything."""
        found = self.allow("v01", "Household serial number")
        self.assertEqual(kc.HOUSEHOLD, found.role)
        self.assertIn("label", found.reason)
        self.assertEqual(kc.PERSON_LINE,
                         self.allow("v02", "Line number of the person").role)
        self.assertEqual(kc.SAMPLING_UNIT,
                         self.allow("a1", "Primary sampling unit").role)

    def test_the_roster_line_number_is_allowed(self):
        """Angelo confirmed it: the line number inside the household is
        an interview key, not a characteristic of the person."""
        for name in ("line", "lineno", "line_no", "memberno", "pno",
                     "roster_no"):
            with self.subTest(name=name):
                self.assertEqual(kc.PERSON_LINE, self.allow(name).role)

    def test_a_case_difference_changes_nothing(self):
        self.assertTrue(kc.decide("HHID").allowed)
        self.assertTrue(kc.decide("PSU", "PRIMARY SAMPLING UNIT").allowed)

    def test_split_columns_keeps_both_sides(self):
        allowed, refused = kc.split_columns(
            [("hhid", "Household identifier"), ("age", "Age in years"),
             ("pid", "Person line number"), ("wage", "Monthly wage")])
        self.assertEqual(["hhid", "pid"], [d.column for d in allowed])
        self.assertEqual(["age", "wage"], [d.column for d in refused])


class TestTheRefusedColumns(unittest.TestCase):
    """The direction that must not let a person's characteristic in."""

    def refuse(self, name, label=""):
        found = kc.decide(name, label)
        self.assertFalse(found.allowed,
                         f"{name} was allowed as {found.role}")
        return found

    def test_the_four_angelo_named_are_refused(self):
        self.assertIn("age", self.refuse("age").reason)
        self.assertIn("sex", self.refuse("sex").reason)
        self.assertIn("education",
                      self.refuse("b4_q7", "education level").reason)
        self.assertIn("wage", self.refuse("wage").reason)

    def test_every_characteristic_of_the_person_is_refused(self):
        for name in ("age", "sex", "gender", "educat4", "educy", "school",
                     "empstat", "lstatus", "njobs", "hours", "wage",
                     "salary", "income", "industrycat10", "occup",
                     "isic_version", "marital", "migrant", "relationharm",
                     "religion", "weight", "pweight"):
            with self.subTest(name=name):
                self.refuse(name)

    def test_the_label_refuses_what_the_name_hides(self):
        """The dangerous case. ``q7`` and ``b12a`` say nothing, so a rule
        that reads names alone would have to allow or refuse them
        blindly. The label decides."""
        self.assertIn("employment",
                      self.refuse("q7", "Main activity last week").reason)
        self.assertIn("wage", self.refuse("b12a", "Monthly wages").reason)
        self.assertIn("education",
                      self.refuse("s3q2", "Highest grade completed").reason)

    def test_a_word_form_of_the_same_topic_is_refused(self):
        """The dangerous pair is an identifier NAME with a person's
        LABEL. A pattern that only knows the word "education" lets
        "years of schooling" and "educational attainment" through, and
        the key then carries a characteristic of the person."""
        for name, label, topic in (
                ("hhid", "Years of schooling", "education"),
                ("sl_no", "Years of schooling completed", "education"),
                ("pid", "Schooling years", "education"),
                ("year", "Educational attainment", "education"),
                ("serial", "Occupational category", "occupation"),
                ("id", "Industrial branch", "industry"),
                ("hhno", "Schools attended", "education")):
            with self.subTest(label=label):
                self.assertIn(topic, self.refuse(name, label).reason)

    def test_the_wider_pattern_still_allows_a_real_key_label(self):
        """The other direction. A pattern wide enough to catch every
        word form must not swallow the labels a key actually carries."""
        for name, label in (("hhid", "Household identifier"),
                            ("psu", "Primary sampling unit"),
                            ("sl_no", "Serial number of the schedule"),
                            ("v01", "Household serial number"),
                            ("month", "Month of the interview"),
                            ("ea_code", "Enumeration area code")):
            with self.subTest(label=label):
                found = kc.decide(name, label)
                self.assertTrue(found.allowed,
                                f"{name} was refused: {found.reason}")

    def test_a_refusal_beats_an_allowance(self):
        """A column that reads as a period by its name and as a birth
        date by its label is refused. The mistake that costs a wrong
        merge is the one in the other direction."""
        found = self.refuse("month", "Month of birth")
        self.assertIn("birth", found.reason)

    def test_a_column_nobody_can_name_is_refused(self):
        found = self.refuse("v37")
        self.assertIn("no label", found.reason)
        found = self.refuse("v37", "Some answer")
        self.assertIn("neither the name nor the label", found.reason)

    def test_a_household_characteristic_is_not_a_household_key(self):
        """``hh_size`` carries the word household and is still not an
        identifier."""
        self.refuse("hh_size", "Household size")
        self.refuse("hh_income", "Household income")

    def test_the_refusal_names_the_column_and_the_reason(self):
        found = kc.decide("age", "Age in years")
        self.assertEqual("age", found.column)
        self.assertTrue(found.reason.strip())
        self.assertEqual("", found.role)


class TestTheLevelAndTheList(unittest.TestCase):
    def test_a_key_with_a_line_number_is_a_person_key(self):
        self.assertEqual("person", kc.level_of([kc.HOUSEHOLD,
                                                kc.PERSON_LINE]))
        self.assertEqual("household", kc.level_of([kc.HOUSEHOLD,
                                                   kc.SAMPLING_UNIT]))

    def test_the_four_levels_are_the_ones_the_plan_understands(self):
        self.assertEqual(("household", "person", "job", "activity"),
                         kc.LEVELS)

    def test_the_allowed_list_can_be_read_at_any_time(self):
        text = kc.describe_allowed()
        for role in kc.ROLES:
            self.assertIn(role, text)
        self.assertIn("sex", text)
        self.assertIn("wages", text)


if __name__ == "__main__":
    unittest.main()
