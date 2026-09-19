"""Tests for the flags and the one block on a key column.

The flags and the block are tested in BOTH directions. A check that
stops a real identifier is as bad as one that hides an amount of money:
it would stop a real survey from ever finding its keys, and a person
would turn it off.

CHANGED (2026-09-18, flags), for the whole file. At 6fa9853 this file
tested three hard vetoes. The owner approved: "Word checks become flags.
Only measured facts block." So every test that asserted a refusal read
from a NAME, a LABEL or a ROLE now asserts a FLAG of the same kind with
the same words, on a column that is still allowed. The tests of the
fractional values still assert a refusal: it is the one block here. Each
changed test says so in a note that starts with "CHANGED (2026-09-18".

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
        """CHANGED (2026-09-18, flags). age and wage were in the refused
        list. split_columns reads no value, so nothing is blocked, and the
        two columns carry their flags. The fractional block needs the
        values: key_tools.split_dataset reads them."""
        allowed, refused = kc.split_columns(
            [("hhid", "Household identifier"), ("age", "Age in years"),
             ("pid", "Person line number"), ("wage", "Monthly wage")])
        self.assertEqual(["hhid", "age", "pid", "wage"],
                         [d.column for d in allowed])
        self.assertEqual([], refused)
        self.assertEqual({"age": [kc.PERSON_FLAG], "wage": [kc.MONEY_FLAG]},
                         {d.column: [f.kind for f in d.flags]
                          for d in allowed if d.flags})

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


class TestTheFlagsMarkWhatTheyMust(unittest.TestCase):
    """The direction that must not hide a person's characteristic.

    CHANGED (2026-09-18, flags). The class was TestTheVetoesStopWhatTheyMust
    and its helper ``refuse`` asserted that the column was not allowed.
    The helper is ``flagged`` now: the column is allowed, and it carries
    a flag whose reason holds the same words the refusal held."""

    def flagged(self, name, label="", **options):
        found = kc.decide(name, label, **options)
        self.assertTrue(found.allowed, f"{name} was blocked: {found.reason}")
        self.assertTrue(found.flags, f"{name} carries no flag")
        return found

    def test_the_four_angelo_named_are_flagged(self):
        """CHANGED (2026-09-18, flags). Was
        test_the_four_angelo_named_are_refused. The same four columns
        carry the same words, as flags."""
        self.assertIn("age", kc.flag_text(self.flagged("age")))
        self.assertIn("sex", kc.flag_text(self.flagged("sex")))
        self.assertIn("education", kc.flag_text(
            self.flagged("b4_q7", "education level")))
        self.assertIn("wage", kc.flag_text(self.flagged("wage")))

    def test_every_characteristic_of_the_person_is_flagged(self):
        """CHANGED. ``weight`` and ``pweight`` left this list. A sampling
        weight is not one of the three vetoes the owner's design keeps;
        its decimal values stop it (veto b), as the next test shows.

        CHANGED (2026-09-18, flags). Was
        test_every_characteristic_of_the_person_is_refused. Each column
        now carries a flag in place of a refusal."""
        for name in ("age", "sex", "gender", "educat4", "educy", "school",
                     "empstat", "lstatus", "njobs", "hours", "wage",
                     "salary", "income", "industrycat10", "occup",
                     "isic_version", "marital", "migrant", "relationharm",
                     "religion"):
            with self.subTest(name=name):
                self.flagged(name)

    def test_a_decimal_weight_is_refused_by_its_values(self):
        """CHANGED (2026-09-18, flags). The kind was read from
        ``found.veto`` as VALUES_VETO. The field is ``block`` now, and the
        kind is FRACTIONAL_BLOCK. The refusal is the same."""
        profile = {"numeric": True, "fractional_values": 40,
                   "distinct": 17, "nonmissing": 40}
        found = kc.decide("weight", "Survey weight", profile=profile)
        self.assertFalse(found.allowed)
        self.assertEqual(kc.FRACTIONAL_BLOCK, found.block)
        self.assertIn("fractional part", found.reason)

    def test_the_label_flags_what_the_name_hides(self):
        """The dangerous case. ``q7`` and ``b12a`` say nothing, so a rule
        that reads names alone would have to allow or refuse them
        blindly. The label decides.

        CHANGED (2026-09-18, flags). Was
        test_the_label_refuses_what_the_name_hides. The label now gives a
        flag with the same words."""
        self.assertIn("employment", kc.flag_text(
            self.flagged("q7", "Main activity last week")))
        self.assertIn("wage", kc.flag_text(
            self.flagged("b12a", "Monthly wages")))
        self.assertIn("education", kc.flag_text(
            self.flagged("s3q2", "Highest grade completed")))

    def test_a_word_form_of_the_same_topic_is_flagged(self):
        """The dangerous pair is an identifier NAME with a person's
        LABEL. A pattern that only knows the word "education" lets
        "years of schooling" and "educational attainment" through, and
        the key then carries a characteristic of the person.

        CHANGED (2026-09-18, flags). Was
        test_a_word_form_of_the_same_topic_is_refused. Each pair now
        carries a flag with the topic."""
        for name, label, topic in (
                ("hhid", "Years of schooling", "education"),
                ("sl_no", "Years of schooling completed", "education"),
                ("pid", "Schooling years", "education"),
                ("year", "Educational attainment", "education"),
                ("serial", "Occupational category", "occupation"),
                ("id", "Industrial branch", "industry"),
                ("hhno", "Schools attended", "education")):
            with self.subTest(label=label):
                self.assertIn(topic, kc.flag_text(self.flagged(name, label)))

    def test_the_wider_pattern_still_allows_a_real_key_label(self):
        """The other direction. A pattern wide enough to catch every
        word form must not swallow the labels a key actually carries.

        CHANGED (2026-09-18, flags). The test asserted ``allowed``, which
        no word can take away now. It asserts that no flag marks these
        labels, which is the same direction and a stronger check."""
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
                self.assertEqual((), found.flags)

    def test_a_flag_beats_an_identifier_name(self):
        """A column that reads as a period by its name and as a birth
        date by its label is flagged. The mistake that costs a wrong
        merge is the one in the other direction.

        CHANGED (2026-09-18, flags). Was
        test_a_refusal_beats_an_identifier_name. The label gives a flag
        with the word "birth"."""
        found = self.flagged("month", "Month of birth")
        self.assertIn("birth", kc.flag_text(found))

    def test_a_column_nobody_can_name_is_left_to_the_model(self):
        """CHANGED. At 1b1a186 the rule refused ``v37`` because no word
        list explained it. The owner's design removes that refusal: a
        column enters a key only through the model's universe, and no
        veto stops an unlabelled code. The universe tests prove that
        ``v37`` stays out when the model leaves it out."""
        self.assertTrue(kc.decide("v37").allowed)
        self.assertTrue(kc.decide("v37", "Some answer").allowed)
        self.assertEqual("", kc.decide("v37").role)

    def test_a_household_amount_is_flagged(self):
        """CHANGED. ``hh_size`` with the label "Household size" was
        refused because no word list explained it. It is no veto's
        business: it is not a characteristic of the person, its values are
        codes, and it names no money. The model leaves it out of the
        universe. A household amount is still refused, by veto (c).

        CHANGED (2026-09-18, flags). Was
        test_a_household_amount_is_refused. The household income carries
        the money flag, and hh_size carries no flag."""
        found = self.flagged("hh_income", "Household income")
        self.assertEqual([kc.MONEY_FLAG], [f.kind for f in found.flags])
        self.assertEqual((), kc.decide("hh_size", "Household size").flags)

    def test_the_flag_names_the_column_and_the_reason(self):
        """CHANGED (2026-09-18, flags). Was
        test_the_refusal_names_the_column_and_the_reason, and it read the
        kind PERSON_VETO from ``found.veto``. The flag carries the kind
        PERSON_FLAG and a reason."""
        found = kc.decide("age", "Age in years")
        self.assertEqual("age", found.column)
        self.assertTrue(found.flags[0].reason.strip())
        self.assertEqual("", found.role)
        self.assertEqual(kc.PERSON_FLAG, found.flags[0].kind)


class TestTheScopeOfEachFlag(unittest.TestCase):
    """Flag (a) marks the primary key of a survey file. The money flag,
    the spread flag and the fractional block apply to every key.

    CHANGED (2026-09-18, flags). The class was TestTheScopeOfEachVeto.
    Each scope is the same. What was a refusal in that scope is a flag,
    and the fractional block is still a refusal."""

    def test_a_characteristic_is_flagged_in_a_survey_files_primary_key(self):
        """CHANGED (2026-09-18, flags). Was
        test_a_characteristic_is_refused_in_a_survey_files_primary_key.
        The column is allowed and carries PERSON_FLAG."""
        for name in ("sex", "age", "marital", "migrant"):
            with self.subTest(name=name):
                found = kc.decide(name, "", kc.PRIMARY_KEY, kc.OBSERVATIONAL)
                self.assertTrue(found.allowed)
                self.assertEqual([kc.PERSON_FLAG],
                                 [f.kind for f in found.flags])

    def test_a_characteristic_may_key_a_table_or_join(self):
        """An aggregate table by age group and sex is keyed on both. The
        owner's veto (a) names the primary key of a survey file, so it
        stops nothing else.

        CHANGED (2026-09-18, flags). The test also asserts that no flag
        marks the two columns outside that scope, which is stronger."""
        for name in ("sex", "age"):
            with self.subTest(name=name):
                table = kc.decide(name, "", kc.PRIMARY_KEY, kc.AGGREGATE)
                joins = kc.decide(name, "", kc.JOIN_KEY, kc.OBSERVATIONAL)
                self.assertTrue(table.allowed)
                self.assertTrue(joins.allowed)
                self.assertEqual((), table.flags)
                self.assertEqual((), joins.flags)

    def test_money_is_flagged_for_every_purpose_and_role(self):
        """CHANGED (2026-09-18, flags). Was
        test_money_is_refused_for_every_purpose_and_role. The column is
        allowed and carries MONEY_FLAG in every purpose and role."""
        for purpose in kc.PURPOSES:
            for role in kc.DATASET_ROLES:
                with self.subTest(purpose=purpose, role=role):
                    found = kc.decide("hhno2", "Monthly pay (pesos)",
                                      purpose, role)
                    self.assertTrue(found.allowed)
                    self.assertEqual([kc.MONEY_FLAG],
                                     [f.kind for f in found.flags])

    def test_decimals_are_refused_for_every_purpose_and_role(self):
        """CHANGED (2026-09-18, flags). The kind was read from
        ``found.veto`` as VALUES_VETO. It is ``found.block`` and
        FRACTIONAL_BLOCK now. The refusal is the same."""
        profile = {"numeric": True, "fractional_values": 3, "distinct": 3}
        for purpose in kc.PURPOSES:
            for role in kc.DATASET_ROLES:
                with self.subTest(purpose=purpose, role=role):
                    found = kc.decide("hhid", "Household identifier",
                                      purpose, role, profile=profile)
                    self.assertFalse(found.allowed)
                    self.assertEqual(kc.FRACTIONAL_BLOCK, found.block)

    def test_the_models_domain_role_follows_the_domain_rule(self):
        """A column the model itself calls an industry code is flagged in
        the key of a survey file, whatever its name says, and it joins
        with no flag.

        CHANGED (2026-09-18, flags). The primary key was refused with
        "never identifies a person". It is allowed now, with DOMAIN_FLAG
        and the reason "rarely identifies a person"."""
        found = kc.decide("v12", "", kc.PRIMARY_KEY, kc.OBSERVATIONAL,
                          role=kc.INDUSTRY_CODE)
        self.assertTrue(found.allowed)
        self.assertEqual([kc.DOMAIN_FLAG], [f.kind for f in found.flags])
        self.assertIn("rarely identifies a person", kc.flag_text(found))
        joins = kc.decide("v12", "", kc.JOIN_KEY, kc.OBSERVATIONAL,
                          role=kc.INDUSTRY_CODE)
        self.assertTrue(joins.allowed)
        self.assertEqual((), joins.flags)
        self.assertEqual("industry", joins.concept)


class TestThePersonOverrules(unittest.TestCase):
    """A person can lift the fractional block, and the decision says so."""

    def test_an_override_lets_a_blocked_column_through(self):
        """CHANGED (2026-09-18, flags). Was
        test_an_override_lets_a_vetoed_column_through, on age and on a
        pay column, which were vetoes. Those two carry flags now and need
        no override. The override matters only for the fractional block,
        so the test lifts that block on two columns with decimal values,
        and it asserts that the flags of pay stay."""
        profile = {"numeric": True, "fractional_values": 5, "distinct": 9}
        for name, label in (("hhid", "Household identifier"),
                            ("pay", "Monthly pay (pesos)")):
            with self.subTest(name=name):
                self.assertFalse(kc.decide(name, label,
                                           profile=profile).allowed)
                found = kc.decide(name, label, profile=profile,
                                  overridden=True)
                self.assertTrue(found.allowed)
                self.assertTrue(found.person_decision)
                self.assertEqual(kc.FRACTIONAL_BLOCK, found.block)
                self.assertTrue(found.reason.startswith(
                    kc.PERSON_DECISION + ":"))
        self.assertEqual([kc.MONEY_FLAG], [f.kind for f in kc.decide(
            "pay", "Monthly pay (pesos)", profile=profile,
            overridden=True).flags])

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
        name, and the test holds the two names together.

        CHANGED (2026-09-18, flags). The text describes four flags and
        four blocks, so the test looks for each of them in place of the
        three vetoes. "wages" left the text: the money flag says "Money,
        an amount or a rate".

        CHANGED (2026-09-18, key report). The last assertion held the two
        names to one text. The prep chat submits no universe, so its text
        now differs in two sentences: the first one, about the universe,
        and the one about a kept flag. The test holds the roles, the four
        flags and the four blocks to one text, and holds describe_allowed
        to describe_rule(prep_chat=True)."""
        text = kc.describe_rule()
        for role in kc.UNIVERSE_ROLES:
            self.assertIn(role, text)
        self.assertIn("sex", text)
        self.assertIn("primary key of a survey file", text)
        self.assertIn("continuous quantity", text)
        self.assertIn("Money, an amount or a rate", text)
        self.assertIn("A flag never stops a column", text)
        self.assertIn("fractional part", text)
        # The prep chat reads the rule under its old name, with the same
        # roles, flags and blocks.
        prep = kc.describe_allowed()
        self.assertEqual(prep, kc.describe_rule(prep_chat=True))

        def span(said, first, last):
            start = said.index(first)
            return said[start:said.index("\n", said.index(last, start))]

        self.assertEqual(span(text, "  - ", "  d. "),
                         span(prep, "  - ", "  d. "))
        self.assertEqual(text[text.index("BLOCKS."):],
                         prep[prep.index("BLOCKS."):])
        self.assertIn("You name these variables", text)
        self.assertNotIn("You name these variables", prep)
        self.assertIn("panel of set_assembly_step", prep)


if __name__ == "__main__":
    unittest.main()
