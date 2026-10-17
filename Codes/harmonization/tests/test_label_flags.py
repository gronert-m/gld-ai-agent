"""The label checks flag, they never block (2026-10-17).

Owner, 2026-10-17: "Please stop having so strict checks. Remove the checks.
Checking the page and the code, and letting that block the proposal." The
recode label rule (source_labels) no longer refuses a proposal in the fill
or in [s]. Each fault becomes one flag line of the column, which the
proposal, the acceptance receipt and the card keep. The person decides on
the card, and [a] approves a flagged card.

Every column, code, page and document is invented. The fill and the card
conversation run with scripted runners. No model call and no network call
happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import copy
import json
from pathlib import Path
import sys
import unittest

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import geo_fixtures as geo  # noqa: E402
import proposal_review  # noqa: E402
import proposal_transport  # noqa: E402
import source_labels  # noqa: E402
import test_card_label_override as override_tests  # noqa: E402
import test_section_run as run_tests  # noqa: E402
import test_source_labels as label_tests  # noqa: E402

# The flag of the urban recode of the fixture: Urban_Rural codes 1 and 2
# have no value label and no cited source.
URBAN_FLAG = ("Codes 1 and 2 of Urban_Rural have no value label and no cited "
              "source. The agent mapped code 1 to 1 Urban and code 2 to 0 Rural.")


def read(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def joined(lines) -> str:
    return " ".join(" ".join(lines).split())


def flags(proposal) -> list[str]:
    return [item["issue"] for item in proposal["limitations"]
            if item["needed_evidence"] == source_labels.FLAG_EVIDENCE]


class TheFillFlagTests(unittest.TestCase):
    """The autonomous fill: accepted with the flag, card, restart, [a]."""

    def setUp(self):
        self.case = run_tests.SectionRunTests(
            methodName="test_yes_runs_find_fill_and_two_cards")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        # Urban_Rural has observed codes but no dataset value labels.
        self.case.case.plant(
            extra_columns={"Region": [1, 2, 3, 2],
                           "Urban_Rural": [1, 2, 1, 1]},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"}})

    def test_the_fill_accepts_the_recode_and_the_card_flags_it(self):
        script = run_tests.Script()
        code, lines = self.case.front_door(script, "yes", "a", None)
        self.assertEqual(2, code, "\n".join(lines))
        fills = self.case.fills(script)
        self.assertEqual(1, len(fills))
        self.assertEqual(1, fills[0]["requests"])
        self.assertEqual(["accepted", "accepted"],
                         [reply["status"] for reply in fills[0]["replies"]])
        attempt = self.case.current("urban")
        proposal = read(attempt / "proposal.json")
        # The code keeps the agent's mapping.
        self.assertEqual([[1], [2]], [row["source_codes"] for row in
                                      proposal["construction"]["mapping"]])
        self.assertEqual([1, 0], [row["target"] for row in
                                  proposal["construction"]["mapping"]])
        self.assertEqual([URBAN_FLAG], flags(proposal))
        receipt = read(attempt / "acceptance.json")
        override = receipt["validation"]["source_label_override"]
        self.assertEqual("label_check", override["basis"])
        self.assertEqual({"Urban_Rural": URBAN_FLAG}, override["flags"])
        # The card shows the flag in NOTES, whole.
        self.assertIn("limit: " + URBAN_FLAG, joined(lines))
        self.assertFalse(any("..." in line for line in lines
                             if "Urban_Rural" in line or "Rural." in line))
        result = read(attempt / "result.json")
        counts = {row["code"]: row["rows"] for row in result["summary"]["distribution"]}
        self.assertEqual((3, 1), (counts[1], counts[0]))
        self.assertFalse((attempt / "approval.json").exists())

        # A restart builds no runner, shows the flag again, and [a] approves.
        proposal_before = (attempt / "proposal.json").read_bytes()
        code, resumed = self.case.run_section(None, "a")
        self.assertEqual(0, code, "\n".join(resumed))
        self.assertIn("limit: " + URBAN_FLAG, joined(resumed))
        approval = read(attempt / "approval.json")
        self.assertTrue(approval["review_acknowledged"])
        self.assertEqual("review", approval["checker_status"])
        self.assertEqual(proposal_before, (attempt / "proposal.json").read_bytes())
        self.assertEqual("approve", proposal_review.inspect_attempt(attempt).decision)

    def test_a_labeled_column_gets_no_flag(self):
        # The other direction: the dataset labels of Urban_Rural.
        self.case.case.plant(
            extra_columns={"Region": [1, 2, 3, 2],
                           "Urban_Rural": [1, 2, 1, 1]},
            extra_labels={"Region": "Region of residence",
                          "Urban_Rural": "Type of settlement"},
            extra_value_labels={"Region": {1: "Alpha", 2: "Beta", 3: "Gamma"},
                                "Urban_Rural": {1: "Urban", 2: "Rural"}})
        script = run_tests.Script()
        code, lines = self.case.front_door(script, *run_tests.SectionRunTests.FULL)
        self.assertEqual(0, code, "\n".join(lines))
        attempt = self.case.current("urban")
        self.assertEqual([], flags(read(attempt / "proposal.json")))
        self.assertNotIn("source_label_override",
                         read(attempt / "acceptance.json")["validation"])
        self.assertNotIn("no value label", joined(lines))


class TheRevisionFlagTests(override_tests.CardLabelOverrideTests):
    """[s]: a revision with the same fault is accepted with the flag."""

    def test_the_revision_flag_names_every_code_in_plain_words(self):
        attempt, lines = self.revise_and_pause()
        flag = ("Applied at your request. Source labels could not be verified "
                "automatically. " + URBAN_FLAG)
        self.assertEqual([flag], flags(read(attempt / "proposal.json")))
        self.assertIn("limit: " + flag, joined(lines))

    # The two inherited tests run in test_card_label_override.py.
    test_requested_recode_executes_warns_and_resumes_to_explicit_approval = None
    test_recovered_receipt_and_carried_attempt_keep_the_warning = None


class TheTransportTests(unittest.TestCase):
    """The draft session: only a real schema or contract fault refuses."""

    session = label_tests.PersonLabelOverrideTests.session
    submit = label_tests.PersonLabelOverrideTests.submit
    proposal = label_tests.PersonLabelOverrideTests.proposal

    def test_a_schema_fault_with_a_label_fault_is_still_refused(self):
        proposal = self.proposal()
        proposal.pop("domain")
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as error:
            self.submit(proposal)
        self.assertNotIn("SourceLabelError", str(error.exception))
        bad = self.proposal()
        bad["construction"]["unmapped"] = "invented_unmapped_rule"
        with self.assertRaises(proposal_transport.ProposalRepairRequired):
            self.submit(bad)
        # The other direction: the same label fault alone is accepted.
        accepted, _ = self.submit(self.proposal())
        self.assertEqual(1, len(flags(accepted)))

    def test_a_label_fault_and_a_quote_fault_give_one_line_for_the_column(self):
        proposal = label_tests.with_source(self.proposal(), page=5, codes=(1,),
                                           labels={1: "No schooling"})
        proposal["construction"]["mapping"].append(
            {"source_codes": [3], "target": 4, "evidence_refs": ["e1"]})
        observed = source_labels.observed_labels(
            label_tests.profile({1: "", 2: "", 3: ""}))
        found = source_labels.problems(proposal, {"re_ed": observed},
                                       label_tests.texts_of())
        self.assertEqual({"no_label", "quote_not_found"}, {item.kind for item in found})
        self.assertEqual(
            {"re_ed": "Codes 2 and 3 of re_ed have no value label and no cited "
                      "source. The agent mapped code 2 to 2 never married and "
                      "code 3 to 4 divorced/separated. The labels of code 1 of "
                      "re_ed come from page 5 of labor-form. Code did not find "
                      "the quote on that page."},
            source_labels.flag_texts(found, "marital"))

    def test_a_later_checked_source_removes_the_fill_flag(self):
        accepted, _ = self.submit(self.proposal())
        self.assertEqual(1, len(flags(accepted)))
        revised, validation = self.submit(label_tests.with_source(accepted))
        self.assertEqual([], flags(revised))
        self.assertNotIn("source_label_override", validation)


class TheCardLineTests(unittest.TestCase):
    """The card: every code, no cut, and the file name of the document."""

    setUp = label_tests.TheCardTests.setUp
    card = label_tests.TheCardTests.card

    def test_twelve_codes_show_whole_and_the_file_name_replaces_the_id(self):
        keys = tuple(str(code) for code in range(1, 13))
        found = [source_labels.Problem(
            "quote_not_found", "Region", keys, ("/evidence/1/quote",),
            evidence_id="e2", page=7, document_id="labor-form", question="Q10")]
        text = source_labels.flag_texts(found, "subnatid1")["Region"]
        self.assertEqual(
            "The labels of codes 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11 and 12 of "
            "Region come from page 7 of labor-form. Code did not find the quote "
            "on that page.", text)
        shared = json.loads(self.case.shared.read_text())
        shared["questionnaires"] = {"documents": [
            {"id": "labor-form", "ref": "Doc/Questionnaires/labor.pdf"}], "files": []}
        label_tests.variable_cards.write_json(self.case.shared, shared)
        proposal = geo.subnatid1_recode()
        proposal["limitations"] = [{
            "affected_refs": ["Region"], "issue": text,
            "needed_evidence": source_labels.FLAG_EVIDENCE}]
        card = self.card(self.case.attempt(proposal, name="f-1"))
        self.assertIn("limit: The labels of codes 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, "
                      "11 and 12 of Region come from page 7 of labor.pdf. Code "
                      "did not find the quote on that page.", joined([card]))
        self.assertNotIn("...", card)
        self.assertNotIn("more", card)
        # The other direction: another limitation keeps the document id.
        other = copy.deepcopy(proposal)
        other["limitations"][0]["needed_evidence"] = "Invented other evidence."
        card = self.card(self.case.attempt(other, name="f-2"))
        self.assertIn("page 7 of labor-form.", joined([card]))


if __name__ == "__main__":
    unittest.main()
