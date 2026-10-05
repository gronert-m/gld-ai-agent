"""The rule "code - name" of subnatid1 (code_name.py).

Added (2026-10-05, the subnatid1 rule "code - name"). A run gave "Western"
where the earlier runs gave "1 - Western". Owner, 2026-10-05, on the rule
"code - name": "ok add it in the next things to do". The agent chooses the
source column and the construction, and code writes "<code> - <name>".

Each rule runs in both directions: code writes the text when the source has
a code and a name, and code leaves a correct proposal alone (a column of
names, a column of codes with no names, a recode that groups codes, another
variable). The Stata test runs the rows of Python and Stata on the same
invented data when GLD_STATA_EXE is set. Every survey, column, code, label
and value in here is invented. No model call and no network call happen.
"""
from __future__ import annotations

import copy
import json
import os
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_name  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_transport  # noqa: E402
import source_labels  # noqa: E402
import test_geo_stata_parity as parity  # noqa: E402
import test_section_fill as fill_tests  # noqa: E402
import test_variable_card as card_tests  # noqa: E402
from test_household_fill import with_fill  # noqa: E402
from test_schema_catalog import source, unresolved  # noqa: E402
from test_template_adapter import render  # noqa: E402
from test_variable_executor import TYPES, copy_proposal  # noqa: E402

NAN = float("nan")
REPAIR = proposal_transport.REPAIR_TOOL_NAME
# The region labels are invented.
WEST = (("1", "Western"), ("2", "Eastern"), ("3", "Northern"))


def observed(pairs=WEST, kind="numeric"):
    """The observed labels of one invented column, as the fill reads them."""
    return source_labels.observed_labels({
        "status": "enumerated", "kind": kind,
        "values": [{"raw_value": code, "effective_value_label": label}
                   for code, label in pairs]})


def recode(targets, column="Region", codes=None):
    """An invented subnatid1 recode, one row for each target."""
    proposal = geo.subnatid1_recode(tuple(targets))
    proposal["sources"] = [source(column)]
    proposal["evidence"][0]["reference"] = column
    construction = proposal["construction"]
    construction["source_id"] = column
    for row, code in zip(construction["mapping"], codes or range(1, len(targets) + 1)):
        row["source_codes"] = [code]
    return proposal


def targets(proposal):
    return [row["target"] for row in proposal["construction"]["mapping"]]


class WrittenTargetTests(unittest.TestCase):
    """Code writes "<code> - <name>" from the labels of a code column."""

    def test_a_labelled_code_column_gives_code_and_name(self):
        written = code_name.written_targets(
            recode(("Western", "Eastern", "Northern")), observed())
        self.assertEqual(["1 - Western", "2 - Eastern", "3 - Northern"],
                         targets(written))

    def test_the_name_comes_from_the_label(self):
        # The code alone, a longer name and a translated name each get the
        # label of their code.
        written = code_name.written_targets(
            recode(("1", "Western Region", "North")), observed())
        self.assertEqual(["1 - Western", "2 - Eastern", "3 - Northern"],
                         targets(written))

    def test_a_correct_recode_does_not_change(self):
        proposal = recode(("1 - Western", "2 - Eastern", "3 - Northern"))
        self.assertIsNone(code_name.written_targets(proposal, observed()))
        self.assertEqual((None, None), code_name.apply(proposal, observed()))

    def test_leading_zeros_stay(self):
        # A text code keeps its stored zero, also when the agent drops it.
        text = recode(("Western", "2 - Eastern", "Northern"), column="Region_code",
                      codes=("01", "02", "03"))
        labels = observed((("01", "Western"), ("02", "Eastern"), ("03", "Northern")),
                          kind="string")
        self.assertEqual(["01 - Western", "02 - Eastern", "03 - Northern"],
                         targets(code_name.written_targets(text, labels)))
        # A numeric code keeps the documented width that the agent writes.
        number = recode(("01 - Western", "02 - Eastern", "03"))
        self.assertEqual(["01 - Western", "02 - Eastern", "03 - Northern"],
                         targets(code_name.written_targets(number, observed())))
        # One code with a leading zero sets the width of every code.
        one = recode(("01 - Western", "Eastern", "Northern"))
        self.assertEqual(["01 - Western", "02 - Eastern", "03 - Northern"],
                         targets(code_name.written_targets(one, observed())))
        # With no zero written, a short code stays short: code adds no zero
        # that no document shows.
        plain = recode(("Western", "Eastern", "Northern"), codes=(1, 2, 12))
        labels = observed((("1", "Western"), ("2", "Eastern"), ("12", "Northern")))
        self.assertEqual(["1 - Western", "2 - Eastern", "12 - Northern"],
                         targets(code_name.written_targets(plain, labels)))
        # A label that starts with the code gives its width and its name.
        wide = observed((("1", "01. Western"), ("2", "02) Eastern"),
                         ("3", "03 Northern")))
        self.assertEqual(["01 - Western", "02 - Eastern", "03 - Northern"],
                         targets(code_name.written_targets(
                             recode(("Western", "Eastern", "Northern")), wide)))

    def test_a_label_with_its_code_and_a_dash_gives_the_name(self):
        # The label is invented. It has an en dash after the code.
        labels = observed((("1", "1 \u2013 Western"), ("2", "2-Eastern")))
        self.assertEqual(["1 - Western", "2 - Eastern"], targets(
            code_name.written_targets(recode(("Western", "Eastern")), labels)))

    def test_a_code_label_source_names_a_code_with_no_value_label(self):
        proposal = recode(("Alpha", "Beta"))
        proposal["questions"] = [geo.question("Q10")]
        proposal["bindings"] = [{
            "question_id": "Q10", "source_ids": ["Region"], "status": "matched",
            "code_map": [{"source_id": "Region", "stored_codes": [1, 2],
                          "question_code": 1}]}]
        proposal["bindings"][0]["code_map"] = [
            {"source_id": "Region", "stored_codes": [1], "question_code": 1},
            {"source_id": "Region", "stored_codes": [2], "question_code": 2}]
        no_labels = observed((("1", ""), ("2", "")))
        self.assertEqual(["1 - Alpha", "2 - Beta"],
                         targets(code_name.written_targets(proposal, no_labels)))
        # A withheld profile (no observed labels) still takes the source.
        self.assertEqual(["1 - Alpha", "2 - Beta"],
                         targets(code_name.written_targets(proposal, None)))

    def test_a_code_with_no_name_keeps_its_row(self):
        proposal = recode(("Western", "Eastern", "Other"), codes=(1, 2, 99))
        written = code_name.written_targets(proposal, observed())
        self.assertEqual(["1 - Western", "2 - Eastern", "Other"], targets(written))
        # A label that is only the code is no name.
        only_codes = observed((("1", "1"), ("2", "02")))
        self.assertIsNone(code_name.written_targets(
            recode(("1", "2")), only_codes))

    def test_a_grouping_recode_does_not_change(self):
        # Two codes in one row group areas into a larger area.
        proposal = recode(("North", "South"))
        proposal["construction"]["mapping"][0]["source_codes"] = [1, 3]
        self.assertIsNone(code_name.written_targets(proposal, observed()))

    def test_a_target_with_another_code_does_not_change(self):
        proposal = recode(("4 - Western", "Eastern", "Northern"))
        self.assertEqual(["4 - Western", "2 - Eastern", "3 - Northern"],
                         targets(code_name.written_targets(proposal, observed())))

    def test_other_proposals_do_not_change(self):
        urban = geo.urban_recode()
        self.assertEqual((None, None), code_name.apply(urban, observed()))
        self.assertEqual((None, None),
                         code_name.apply(unresolved("subnatid1"), observed()))
        # A withheld column with no code label source has no names.
        self.assertIsNone(code_name.written_targets(
            recode(("Western", "Eastern", "Northern")), None))
        # The input is not changed in place.
        proposal = recode(("Western", "Eastern", "Northern"))
        before = copy.deepcopy(proposal)
        code_name.written_targets(proposal, observed())
        self.assertEqual(before, proposal)


class CopyRefusalTests(unittest.TestCase):
    """A copy of a code column with names is refused; other copies pass."""

    def test_a_copy_of_a_labelled_code_column_is_refused(self):
        written, refusal = code_name.apply(copy_proposal(), observed())
        self.assertIsNone(written)
        message, locations = refusal
        self.assertIn('rule "code - name"', message)
        self.assertIn("Send a recode of Region with one row for each code", message)
        self.assertIn("CodeNameError at proposal:/construction", message)
        self.assertEqual(("/construction",), locations)
        # The message holds no label text.
        self.assertNotIn("Western", message)

    def test_a_column_of_names_is_a_copy_of_the_names(self):
        proposal = copy_proposal(column="Region_name", conversion="identity")
        names = observed((("Western", ""), ("Eastern", "")), kind="string")
        self.assertEqual((None, None), code_name.apply(proposal, names))
        values = executor.execute_variable(
            proposal, {"Region_name": ["Western", "Eastern", ""]},
            column_types=TYPES).result.after["subnatid1"]
        self.assertEqual(["Western", "Eastern", None], values)

    def test_a_column_of_codes_with_no_names_is_a_copy_of_the_codes(self):
        no_names = observed((("1", ""), ("2", ""), ("3", "")))
        self.assertEqual((None, None), code_name.apply(copy_proposal(), no_names))
        self.assertEqual((None, None), code_name.apply(copy_proposal(), None))
        values = executor.execute_variable(
            copy_proposal(), {"Region": [1.0, 2.0, NAN]},
            column_types=TYPES).result.after["subnatid1"]
        self.assertEqual(["1", "2", None], values)

    def test_a_declared_missing_code_needs_no_name(self):
        labels = observed((("1", "Western"), ("2", "Eastern"), ("99", "")))
        # Code 99 has no name, so a copy of the codes may stay.
        self.assertEqual((None, None), code_name.apply(copy_proposal(), labels))
        # Declared missing, code 99 does not count, so the copy is refused.
        proposal = copy_proposal()
        proposal["sources"][0]["missing_codes"] = [99]
        self.assertIsNotNone(code_name.apply(proposal, labels)[1])

    def test_a_column_with_a_code_that_has_no_name_may_stay_a_copy(self):
        # Only the code 99 has a label, so the codes have no names.
        labels = observed((("1", ""), ("2", ""), ("99", "Not stated")))
        self.assertEqual((None, None), code_name.apply(copy_proposal(), labels))
        # A label that is only the code is no name either.
        only_codes = observed((("1", "1"), ("2", "Eastern")))
        self.assertEqual((None, None), code_name.apply(copy_proposal(), only_codes))


class FillTests(fill_tests.SectionFillCase):
    """The rule in the GEO fill, with the real ProposalDraftSession."""

    def saved(self, variable="subnatid1"):
        return json.loads((self.attempt(variable) / "proposal.json").read_text())

    def test_the_fill_saves_code_and_name(self):
        result, runners = self.fill([[
            geo.call("subnatid1", geo.subnatid1_recode(("Alpha", "Beta", "Gamma"))),
            geo.call("survey", geo.survey_unresolved()),
            geo.call("urban", geo.urban_recode())]])
        self.assertEqual(sorted(geo.BATCH), sorted(result.accepted))
        self.assertEqual("accepted", runners[0].replies[0][0]["status"])
        self.assertEqual(["1 - Alpha", "2 - Beta", "3 - Gamma"],
                         targets(self.saved()))
        self.assertEqual(targets(self.saved()),
                         targets(result.accepted["subnatid1"].proposal))
        # urban keeps its codes.
        self.assertEqual([1, 0], targets(self.saved("urban")))
        # Only the subnatid1 slot has the rule.
        session = runners[0].dispatch.__self__
        self.assertIsNotNone(session.slots["subnatid1"].draft.code_rule)
        self.assertIsNone(session.slots["urban"].draft.code_rule)
        self.assertIsNone(session.slots["survey"].draft.code_rule)

    def test_a_correct_proposal_is_saved_as_sent(self):
        sent = geo.subnatid1_recode()
        result, runners = self.fill([[
            geo.call("subnatid1", sent),
            geo.call("survey", geo.survey_unresolved()),
            geo.call("urban", geo.urban_recode())]])
        self.assertEqual(1, runners[0].replies[0][0]["revision"])
        self.assertEqual(targets(sent), targets(self.saved()))

    def test_a_copy_of_a_labelled_column_gets_a_repair_and_then_code_and_name(self):
        copied = copy_proposal()
        recoded = geo.subnatid1_recode(("Alpha", "Beta", "Gamma"))["construction"]
        result, runners = self.fill([
            [geo.call("subnatid1", copied),
             geo.call("survey", geo.survey_unresolved()),
             geo.call("urban", geo.urban_recode())],
            [(REPAIR, {"variable": "subnatid1", "base_revision": 1, "patch": [
                {"op": "replace", "path": "/construction", "value": recoded}]})],
        ])
        replies = runners[0].replies
        self.assertEqual("repair_required", replies[0][0]["status"])
        self.assertIn('rule "code - name"', replies[0][0]["detail"])
        self.assertEqual(["/construction"], replies[0][0]["locations"])
        self.assertEqual("accepted", replies[1][0]["status"])
        self.assertEqual(sorted(geo.BATCH), sorted(result.accepted))
        self.assertEqual(["1 - Alpha", "2 - Beta", "3 - Gamma"], targets(self.saved()))

    def test_a_copy_of_a_column_of_names_is_accepted(self):
        # district_name is a text column with no value labels.
        copied = copy_proposal(column="district_name", conversion="identity")
        copied["evidence"][0]["reference"] = "district_name"
        result, runners = self.fill([[
            geo.call("subnatid1", copied),
            geo.call("survey", geo.survey_unresolved()),
            geo.call("urban", geo.urban_recode())]])
        self.assertEqual("accepted", runners[0].replies[0][0]["status"])
        self.assertEqual("direct_copy", self.saved()["construction"]["strategy"])


class CardTests(unittest.TestCase):
    """The card of a recode that code wrote shows the code and the name."""

    setUp = card_tests.VariableCardTests.setUp
    attempt = card_tests.VariableCardTests.attempt
    screen = staticmethod(card_tests.VariableCardTests.screen)
    card = card_tests.VariableCardTests.card

    def test_the_card_shows_code_and_name(self):
        labels = observed((("1", "Alpha"), ("2", "Beta"), ("3", "Gamma")))
        written = code_name.written_targets(
            geo.subnatid1_recode(("Alpha", "Beta", "Gamma")), labels)
        text = "\n".join(self.card(self.attempt(written)))
        self.assertRegex(text, r'1 "Alpha"\s+-> "1 - Alpha"')
        self.assertRegex(text, r'3 "Gamma"\s+-> "3 - Gamma"')
        self.assertRegex(text, r'99 "Other"\s+-> missing')

    def test_the_household_fill_still_works(self):
        labels = observed((("1", "Alpha"), ("2", "Beta"), ("3", "Gamma")))
        written = code_name.written_targets(
            with_fill(geo.subnatid1_recode(("Alpha", "Beta", "Gamma"))), labels)
        self.assertIn("household_fill", written["construction"])
        values = executor.execute_variable(
            written, parity.fill_data(), column_types=parity.FILL_TYPES)
        self.assertTrue(values.display["household_fill"]["filled_rows"])
        self.assertIn("1 - Alpha", values.result.after["subnatid1"])


# Each Stata case holds a name, the proposal that the agent sends, the
# observed labels of its source, their kind and the expected rows. Region of
# parity.data() holds 1, 2, 3, 99, a blank and 2.
LABELS_ABC = (("1", "Alpha"), ("2", "Beta"), ("3", "Gamma"))
TEXT_TYPES = {**TYPES, "Region_code": "string"}


def text_code_data():
    return parity.data(Region_code=["01", "02", "03", "99", "", "02"])


STATA_CASES = [
    ("a labelled code column gives code and name",
     lambda: recode(("Alpha", "Beta", "Gamma")), LABELS_ABC, "numeric",
     ["1 - Alpha", "2 - Beta", "3 - Gamma", None, None, "2 - Beta"]),
    ("a documented width keeps its leading zero",
     lambda: recode(("01 - Alpha", "02", "Gamma")), LABELS_ABC, "numeric",
     ["01 - Alpha", "02 - Beta", "03 - Gamma", None, None, "02 - Beta"]),
    ("a text code keeps its leading zero",
     lambda: recode(("Alpha", "Beta", "Gamma"), column="Region_code",
                    codes=("01", "02", "03")),
     (("01", "Alpha"), ("02", "Beta"), ("03", "Gamma")), "string",
     ["01 - Alpha", "02 - Beta", "03 - Gamma", None, None, "02 - Beta"]),
    ("a column of names gives the name",
     lambda: copy_proposal(column="Region_name", conversion="identity"),
     (), "string", ["Alpha", None, " ", "Beta", "Gämma", "Beta"]),
    ("a column of codes with no names gives the code",
     copy_proposal, (("1", ""), ("2", ""), ("3", "")), "numeric",
     ["1", "2", "3", "99", None, "2"]),
]


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class CodeNameStataParityTests(unittest.TestCase):
    """Python and Stata give the same rows for the proposals after the rule."""

    run_stata = parity.GeoStataParityTests.run_stata
    add_case = parity.GeoStataParityTests.add_case

    def test_python_and_stata_give_the_same_rows(self):
        text = ["clear all", "set more off"]
        for name, build, pairs, kind, expected in STATA_CASES:
            sent = build()
            written, refusal = code_name.apply(sent, observed(pairs, kind))
            self.assertIsNone(refusal, name)
            proposal = written or sent
            columns = text_code_data()
            values = executor.execute_variable(
                proposal, columns, column_types=TEXT_TYPES).result.after["subnatid1"]
            self.assertEqual(expected, values, name)
            readable = "tempvar" not in render(proposal, column_types=TEXT_TYPES,
                                               available_columns=set(columns))
            self.add_case(text, name, proposal, columns, readable, TEXT_TYPES)
        # The household fill runs after a recode that code wrote.
        written = code_name.written_targets(
            with_fill(recode(("Alpha", "Beta", "Gamma"))), observed(LABELS_ABC))
        self.add_case(text, "code and name with a household fill", written,
                      parity.fill_data(), True, parity.FILL_TYPES)
        text.append(f'display "{parity.PASSED}"')
        output = self.run_stata("\n".join(text) + "\n")
        self.assertIn(f"\n{parity.PASSED}\n", output, output[-6000:])


if __name__ == "__main__":
    unittest.main()
