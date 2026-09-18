"""Tests for the three hard vetoes on a key column.

The vetoes are the last safety check on the universe the model proposes,
so they are tested in BOTH directions. A veto that stops a real
identifier is as bad as one that lets an amount of money through: it would
stop a real survey from ever finding its keys, and a person would turn it
off.

CHANGED, for the whole file. At 1b1a186 this file tested an ALLOW LIST:
a column was a candidate only when a word list explained its name or its
label, and the decision returned the role the list read. The owner asked
that the model choose the candidates ("the universe of variables for
candidate should use LLM"). The allow list is gone, so ``decide`` now
says only whether a hard veto stops a column. Every assertion that a
column is "allowed" still holds: no veto stops it. The assertions on the
ROLE the list read are changed to the role the caller gives, because the
role now comes from the model's universe. Each changed test says so.
"""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
sys.path.insert(0, str(HERE.parent))

import key_columns as kc  # noqa: E402


class TestTheVetoesDoNotBlockCorrectWork(unittest.TestCase):
    """The direction that must not block correct work."""

    def allow(self, name, label="", **options):
        found = kc.decide(name, label, **options)
        self.assertTrue(found.allowed, f"{name} was refused: {found.reason}")
        return found

    def test_the_plain_english_names_pass_the_vetoes(self):
        """CHANGED. The test asserted the role the allow list read from
        each name. No word list reads a role now: the model gives it in
        its universe. The test still asks that no veto stops a real
        identifier, and it checks that the role is the one the model
        gave, never one a list read."""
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
                self.assertEqual("", self.allow(name).role)
                self.assertEqual(role, self.allow(name, role=role).role)

    def test_a_survey_that_uses_local_words_passes_the_vetoes(self):
        """CHANGED. The test asserted the role the allow list read. The
        local words still pass every veto; the role is the model's."""
        for name in ("hhno", "fsu_no", "seg_no", "sl_no", "q1_2024"):
            with self.subTest(name=name):
                self.allow(name)

    def test_an_opaque_name_passes_the_vetoes(self):
        """CHANGED. The test asserted that the label gave ``v01`` the
        household role. The label is now read by the model, which gives
        the role in its universe. No veto stops these three columns."""
        self.allow("v01", "Household serial number")
        self.allow("v02", "Line number of the person")
        self.allow("a1", "Primary sampling unit")

    def test_the_roster_line_number_passes_the_vetoes(self):
        """Angelo confirmed it: the line number inside the household is
        an interview key, not a characteristic of the person.

        CHANGED. The role assertion reads the model's role now."""
        for name in ("line", "lineno", "line_no", "memberno", "pno",
                     "roster_no"):
            with self.subTest(name=name):
                self.assertEqual(kc.PERSON_LINE,
                                 self.allow(name, role=kc.PERSON_LINE).role)

    def test_a_case_difference_changes_nothing(self):
        self.assertTrue(kc.decide("HHID").allowed)
        self.assertTrue(kc.decide("PSU", "PRIMARY SAMPLING UNIT").allowed)

    def test_split_columns_keeps_both_sides(self):
        allowed, refused = kc.split_columns(
            [("hhid", "Household identifier"), ("age", "Age in years"),
             ("pid", "Person line number"), ("wage", "Monthly wage")])
        self.assertEqual(["hhid", "pid"], [d.column for d in allowed])
        self.assertEqual(["age", "wage"], [d.column for d in refused])

    def test_the_area_type_is_never_vetoed(self):
        """The owner's case. Municipal or non-municipal is a design
        variable, and the model may put it in a primary key."""
        for name, label in (("area", "Area"),
                            ("urban", "Urban or rural"),
                            ("urb_rur", "Area of residence (urban/rural)"),
                            ("munic", "Municipal or non-municipal area")):
            with self.subTest(name=name):
                found = self.allow(name, label, role=kc.AREA_TYPE)
                self.assertEqual("area_type", found.concept)


class TestTheVetoesStopWhatTheyMust(unittest.TestCase):
    """The direction that must not let a person's characteristic in."""

    def refuse(self, name, label="", **options):
        found = kc.decide(name, label, **options)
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
        """CHANGED. ``weight`` and ``pweight`` left this list. A sampling
        weight is not one of the three vetoes the owner's design keeps;
        its decimal values stop it (veto b), as the next test shows."""
        for name in ("age", "sex", "gender", "educat4", "educy", "school",
                     "empstat", "lstatus", "njobs", "hours", "wage",
                     "salary", "income", "industrycat10", "occup",
                     "isic_version", "marital", "migrant", "relationharm",
                     "religion"):
            with self.subTest(name=name):
                self.refuse(name)

    def test_a_decimal_weight_is_refused_by_its_values(self):
        profile = {"numeric": True, "fractional_values": 40,
                   "distinct": 17, "nonmissing": 40}
        found = self.refuse("weight", "Survey weight", profile=profile)
        self.assertEqual(kc.VALUES_VETO, found.veto)
        self.assertIn("fractional part", found.reason)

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

    def test_a_refusal_beats_an_identifier_name(self):
        """A column that reads as a period by its name and as a birth
        date by its label is refused. The mistake that costs a wrong
        merge is the one in the other direction."""
        found = self.refuse("month", "Month of birth")
        self.assertIn("birth", found.reason)

    def test_a_column_nobody_can_name_is_left_to_the_model(self):
        """CHANGED. At 1b1a186 the rule refused ``v37`` because no word
        list explained it. The owner's design removes that refusal: a
        column enters a key only through the model's universe, and no
        veto stops an unlabelled code. The universe tests prove that
        ``v37`` stays out when the model leaves it out."""
        self.assertTrue(kc.decide("v37").allowed)
        self.assertTrue(kc.decide("v37", "Some answer").allowed)
        self.assertEqual("", kc.decide("v37").role)

    def test_a_household_amount_is_refused(self):
        """CHANGED. ``hh_size`` with the label "Household size" was
        refused because no word list explained it. It is no veto's
        business: it is not a characteristic of the person, its values are
        codes, and it names no money. The model leaves it out of the
        universe. A household amount is still refused, by veto (c)."""
        self.refuse("hh_income", "Household income")
        self.assertTrue(kc.decide("hh_size", "Household size").allowed)

    def test_the_refusal_names_the_column_and_the_reason(self):
        found = kc.decide("age", "Age in years")
        self.assertEqual("age", found.column)
        self.assertTrue(found.reason.strip())
        self.assertEqual("", found.role)
        self.assertEqual(kc.PERSON_VETO, found.veto)


class TestTheScopeOfEachVeto(unittest.TestCase):
    """Veto (a) guards the primary key of a survey file. Vetoes (b) and
    (c) guard every key."""

    def test_a_characteristic_is_refused_in_a_survey_files_primary_key(self):
        for name in ("sex", "age", "marital", "migrant"):
            with self.subTest(name=name):
                found = kc.decide(name, "", kc.PRIMARY_KEY, kc.OBSERVATIONAL)
                self.assertFalse(found.allowed)
                self.assertEqual(kc.PERSON_VETO, found.veto)

    def test_a_characteristic_may_key_a_table_or_join(self):
        """An aggregate table by age group and sex is keyed on both. The
        owner's veto (a) names the primary key of a survey file, so it
        stops nothing else."""
        for name in ("sex", "age"):
            with self.subTest(name=name):
                self.assertTrue(kc.decide(name, "", kc.PRIMARY_KEY,
                                          kc.AGGREGATE).allowed)
                self.assertTrue(kc.decide(name, "", kc.JOIN_KEY,
                                          kc.OBSERVATIONAL).allowed)

    def test_money_is_refused_for_every_purpose_and_role(self):
        for purpose in kc.PURPOSES:
            for role in kc.DATASET_ROLES:
                with self.subTest(purpose=purpose, role=role):
                    found = kc.decide("hhno2", "Monthly pay (pesos)",
                                      purpose, role)
                    self.assertFalse(found.allowed)
                    self.assertEqual(kc.MONEY_VETO, found.veto)

    def test_decimals_are_refused_for_every_purpose_and_role(self):
        profile = {"numeric": True, "fractional_values": 3, "distinct": 3}
        for purpose in kc.PURPOSES:
            for role in kc.DATASET_ROLES:
                with self.subTest(purpose=purpose, role=role):
                    found = kc.decide("hhid", "Household identifier",
                                      purpose, role, profile=profile)
                    self.assertFalse(found.allowed)
                    self.assertEqual(kc.VALUES_VETO, found.veto)

    def test_the_models_domain_role_follows_the_domain_rule(self):
        """A column the model itself calls an industry code never keys a
        survey file, whatever its name says, and it still joins."""
        found = kc.decide("v12", "", kc.PRIMARY_KEY, kc.OBSERVATIONAL,
                          role=kc.INDUSTRY_CODE)
        self.assertFalse(found.allowed)
        self.assertIn("never identifies a person", found.reason)
        joins = kc.decide("v12", "", kc.JOIN_KEY, kc.OBSERVATIONAL,
                          role=kc.INDUSTRY_CODE)
        self.assertTrue(joins.allowed)
        self.assertEqual("industry", joins.concept)


class TestThePersonOverrules(unittest.TestCase):
    """A person can overrule a veto, and the decision says so."""

    def test_an_override_lets_a_vetoed_column_through(self):
        for name, label, kind in (("age", "Age in years", kc.PERSON_VETO),
                                  ("pay", "Monthly pay (pesos)",
                                   kc.MONEY_VETO)):
            with self.subTest(name=name):
                self.assertFalse(kc.decide(name, label).allowed)
                found = kc.decide(name, label, overridden=True)
                self.assertTrue(found.allowed)
                self.assertTrue(found.person_decision)
                self.assertEqual(kind, found.veto)
                self.assertTrue(found.reason.startswith(
                    kc.PERSON_DECISION + ":"))

    def test_an_override_on_a_column_no_veto_stops_changes_nothing(self):
        found = kc.decide("hhid", "Household identifier", overridden=True)
        self.assertTrue(found.allowed)
        self.assertFalse(found.person_decision)


class TestNoWordListChoosesACandidate(unittest.TestCase):
    """The allow list is gone. Nothing in the rule reads a role."""

    def test_the_allow_list_is_gone(self):
        for gone in ("ALLOW_RULES", "_allowed_by_rules", "_names"):
            self.assertFalse(hasattr(kc, gone), gone)

    def test_decide_never_invents_a_role(self):
        for name, label in (("psu", "Primary sampling unit"),
                            ("hhid", "Household identifier"),
                            ("subnatid2", ""), ("isic4", "ISIC code"),
                            ("month", "Month of the interview")):
            for purpose in kc.PURPOSES:
                with self.subTest(name=name, purpose=purpose):
                    self.assertEqual("", kc.decide(name, label, purpose,
                                                   kc.LOOKUP).role)


class TestTheLevelAndTheList(unittest.TestCase):
    def test_a_key_with_a_line_number_is_a_person_key(self):
        self.assertEqual("person", kc.level_of([kc.HOUSEHOLD,
                                                kc.PERSON_LINE]))
        self.assertEqual("household", kc.level_of([kc.HOUSEHOLD,
                                                   kc.SAMPLING_UNIT]))

    def test_the_four_levels_are_the_ones_the_plan_understands(self):
        self.assertEqual(("household", "person", "job", "activity"),
                         kc.LEVELS)

    def test_the_rule_can_be_read_at_any_time(self):
        """CHANGED. The test read ``describe_allowed`` and looked for the
        eight identification roles. The text now describes the universe
        roles and the three vetoes, so the test looks for all twelve roles
        and for each veto. The prep chat still reads it under the old
        name, and the test holds the two names together."""
        text = kc.describe_rule()
        for role in kc.UNIVERSE_ROLES:
            self.assertIn(role, text)
        self.assertIn("sex", text)
        self.assertIn("wages", text)
        self.assertIn("never part of the primary key of a survey file", text)
        self.assertIn("values are not codes", text)
        self.assertIn("money, an amount or a rate", text)
        # The prep chat reads the rule under its old name.
        self.assertEqual(text, kc.describe_allowed())


if __name__ == "__main__":
    unittest.main()
