"""The documented version wins (build B3, R2).

Added (2026-10-01, B3, R2). Owner, 2026-10-01: "Yes, the documented version
wins!" When the proposal of industrycat_isic or occup_isco names a version
with checked evidence (an item of revision_evidence_refs: a questionnaire
quote on its page, or a quote of the label of a source column), that
version is the version. The full-match rule decides only when no checked
document names a version. When a full match gives another version, the card
flags it and keeps the documented version.

Every column, label, quote, code and value in here is invented. No model
call and no network call happen. Each rule is tested in both directions.
"""
from __future__ import annotations

import json
from pathlib import Path
import sys
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

import code_built  # noqa: E402
import proposal_review as review  # noqa: E402
import run_fixtures as rf  # noqa: E402
import test_classification_run as tc  # noqa: E402
from test_constructions import pad_proposal  # noqa: E402

# An invented column label that names a version, and an invented page text.
LABEL = "Kind of economic activity, ISIC Rev. 4 four-digit level"
PAGE = "Q20 Main activity of the employer. Code with ISIC Rev. 4 (4 digits)."
EXTRACT = "Activity codes follow ISCO-08 at the unit-group level."


def with_evidence(proposal, *items, refs=None):
    """The proposal with more evidence items, and revision_evidence_refs set
    to ``refs`` (the ids of the new items by default)."""
    proposal["evidence"] = list(proposal["evidence"]) + [dict(item) for item in items]
    proposal["domain"]["revision_evidence_refs"] = (
        list(refs) if refs is not None else [item["id"] for item in items])
    return proposal


def profile(quote, item_id="e2", column="RawCode"):
    return {"id": item_id, "kind": "profile", "reference": column, "page": None,
            "quote": quote}


def questionnaire(quote, item_id="e3", page=4):
    return {"id": item_id, "kind": "questionnaire", "reference": "labor-form",
            "page": page, "quote": quote}


def detail(codes, revision="isic_4", variable="industrycat_isic", width=4):
    proposal, before, approved = tc.padded(codes, width=width, revision=revision,
                                           variable=variable)
    return proposal, before, approved


class TheEvidenceTests(unittest.TestCase):
    LABELS = {"RawCode": [LABEL], "Other": ["Occupation, ISCO-08"]}
    DOCUMENTS = {("labor-form", 4): PAGE, "labor-form": PAGE}

    def found(self, proposal, documents=None, labels=None):
        return code_built.documented_version(
            proposal, self.DOCUMENTS if documents is None else documents,
            self.LABELS if labels is None else labels)

    def test_a_questionnaire_quote_on_its_page_counts(self):
        proposal = with_evidence(pad_proposal(column="RawCode"),
                                 questionnaire("code with ISIC   Rev. 4"))
        self.assertEqual(("isic_4", "a checked questionnaire quote, page 4"),
                         self.found(proposal))
        # The other direction: a quote that is not on the page.
        other = with_evidence(pad_proposal(column="RawCode"),
                              questionnaire("Code with ISIC Rev. 3"))
        self.assertEqual((None, None), self.found(other))
        # A page that the run could not read gives no text.
        self.assertEqual((None, None), self.found(proposal, documents={}))

    def test_a_quote_of_the_extract_only_counts(self):
        proposal = with_evidence(pad_proposal("occup_isco", column="RawCode"),
                                 questionnaire("ISCO-08 at the unit-group level"))
        proposal["domain"]["target_revision"] = "isco_2008"
        documents = {("labor-form", 4): [PAGE, EXTRACT]}
        self.assertEqual(("isco_2008", "a checked questionnaire quote, page 4"),
                         self.found(proposal, documents=documents))
        self.assertEqual((None, None), self.found(
            proposal, documents={("labor-form", 4): [PAGE]}))

    def test_a_quote_of_the_label_of_a_source_column_counts(self):
        proposal = with_evidence(pad_proposal(column="RawCode"), profile("ISIC Rev. 4"))
        self.assertEqual(("isic_4", "a checked column label of RawCode"),
                         self.found(proposal))
        # The other direction: the quote is in the label of a column that is
        # not a source of the proposal.
        other = with_evidence(pad_proposal(column="RawCode"), profile("ISCO-08"))
        self.assertEqual((None, None), self.found(other))
        self.assertEqual((None, None), self.found(proposal, labels={"Other": [LABEL]}))

    def test_an_empty_quote_another_kind_or_an_uncited_item_does_not_count(self):
        empty = with_evidence(pad_proposal(column="RawCode"), profile(""))
        self.assertEqual((None, None), self.found(empty))
        codebook = with_evidence(pad_proposal(column="RawCode"), {
            "id": "e2", "kind": "codebook", "reference": "codebook", "page": 1,
            "quote": "ISIC Rev. 4"})
        self.assertEqual((None, None), self.found(codebook))
        # The item exists, but revision_evidence_refs does not cite it.
        uncited = with_evidence(pad_proposal(column="RawCode"), profile("ISIC Rev. 4"),
                                refs=["e1"])
        self.assertEqual((None, None), self.found(uncited))
        # The fixture of B2 cites a profile item with no quote.
        self.assertEqual((None, None), self.found(pad_proposal(column="RawCode")))

    def test_the_first_item_that_counts_gives_the_words(self):
        proposal = with_evidence(pad_proposal(column="RawCode"),
                                 questionnaire("not on the page"),
                                 profile("ISIC Rev. 4"))
        self.assertEqual(("isic_4", "a checked column label of RawCode"),
                         self.found(proposal))


class TheVersionRuleTests(unittest.TestCase):
    WORDS = "a checked column label of RawCode"

    def test_the_documented_version_wins_over_a_full_match_with_a_flag(self):
        # 1320 and 1421 are in isic_3 and isic_3.1, not in isic_4.
        proposal, before, approved = detail([1320, 1421])
        choice = code_built.version_rule("industrycat_isic", proposal, before, approved,
                                         documented="isic_4", evidence=self.WORDS)
        self.assertEqual(("isic_4", "isic_4", "isic_4"),
                         (choice.version, choice.declared, choice.documented))
        self.assertEqual("the documentation names isic_4 (a checked column label of "
                         "RawCode); the 2 distinct codes do not fully match it",
                         choice.basis)
        self.assertEqual("the 2 distinct codes fully match isic_3 and isic_3.1, and the "
                         "documentation names isic_4: the documented version stands",
                         choice.flag)
        # The other direction: with no documented version the earlier full
        # match wins, as in build B2.
        choice = code_built.version_rule("industrycat_isic", proposal, before, approved)
        self.assertEqual(("isic_3", None), (choice.version, choice.documented))

    def test_a_documented_version_that_is_the_only_full_match_has_no_flag(self):
        # 1111 is in isco_2008 only.
        proposal, before, approved = detail([1111], revision="isco_2008",
                                            variable="occup_isco")
        choice = code_built.version_rule("occup_isco", proposal, before, approved,
                                         documented="isco_2008", evidence=self.WORDS)
        self.assertEqual(("isco_2008", None), (choice.version, choice.flag))
        self.assertEqual("the documentation names isco_2008 (a checked column label "
                         "of RawCode), and the 1 distinct code fully matches it",
                         choice.basis)

    def test_a_tie_that_the_earlier_version_would_win_keeps_the_documented(self):
        # 5120 is in isco_1988 and isco_2008. The B2 rule gives isco_1988.
        proposal, before, approved = detail([5120], revision="isco_2008",
                                            variable="occup_isco")
        self.assertEqual("isco_1988", code_built.version_rule(
            "occup_isco", proposal, before, approved).version)
        choice = code_built.version_rule("occup_isco", proposal, before, approved,
                                         documented="isco_2008", evidence=self.WORDS)
        self.assertEqual("isco_2008", choice.version)
        self.assertIn("and the 1 distinct code fully matches it", choice.basis)
        self.assertEqual("the 1 distinct code fully matches isco_1988, and the "
                         "documentation names isco_2008: the documented version "
                         "stands", choice.flag)

    def test_a_documented_version_with_no_full_match_has_no_flag(self):
        # 9999 is in no ISIC list.
        proposal, before, approved = detail([114, 9999])
        choice = code_built.version_rule("industrycat_isic", proposal, before, approved,
                                         documented="isic_4", evidence=self.WORDS)
        self.assertEqual(("isic_4", None), (choice.version, choice.flag))
        self.assertTrue(choice.basis.endswith(
            "; no version fully matches the 2 distinct codes"))
        # Codes that cannot be tested keep the documented version with the
        # reason of the codes.
        proposal, before, approved = detail([114, 853], width=3)
        choice = code_built.version_rule("industrycat_isic", proposal, before, approved,
                                         documented="isic_4", evidence=self.WORDS)
        self.assertEqual(("isic_4", None), (choice.version, choice.flag))
        self.assertIn("; the codes are padded to 3 digits", choice.basis)

    def test_a_choice_with_four_fields_stays_valid(self):
        choice = code_built.VersionChoice("isic_4", "isic_4", "invented basis", None)
        self.assertIsNone(choice.documented)


def documented_industry(quote):
    def build(opening):
        proposal = tc.industry_codes(opening)
        return with_evidence(proposal, profile(quote, column="IndCode"))
    return build


class TheDocumentedRunTests(tc.ClassificationRunCase):
    # 1320 and 1421 fully match isic_3 and isic_3.1, not isic_4. The invented
    # label of IndCode names ISIC Rev. 4.
    extra = {**tc.ClassificationRunCase.extra, "IndCode": [1320, 4510, 1421, 4510],
             "IndSection": ["", "", "", ""]}

    def setUp(self):
        real = rf.payload_fixtures.PayloadBuilderTests.plant

        def plant(case, *, extra_labels=None, **options):
            return real(case, extra_labels={**(extra_labels or {}), "IndCode": LABEL},
                        **options)

        with mock.patch.object(rf.payload_fixtures.PayloadBuilderTests, "plant", plant):
            super().setUp()

    def test_the_documented_version_sets_the_version_card(self):
        self.script.proposals["industrycat_isic"] = documented_industry("ISIC Rev. 4")
        code, text, _asked = self.run_agent("IND", tc.TheIndustryRunTests.ANSWERS)
        self.assertEqual("done", code, text)
        card = self.card(text, "isic_version")
        flat = " ".join(card.split())
        # CHANGED (2026-10-04, build D2b): the version is on the card of
        # industrycat_isic (the version pair), so its line is 'version:
        # "isic_4" (ISIC Revision 4), set by code from the documentation'; it
        # was 'every row in scope gets "isic_4" (ISIC Revision 4)' on the card
        # of isic_version. The basis, the flag and the task record stay.
        # Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
        self.assertIn('version: "isic_4" (ISIC Revision 4), set by code from the '
                      'documentation', card)
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("basis the documentation names isic_4 (a checked column label "
                      "of IndCode); the 2 distinct codes do not fully match it", flat)
        self.assertIn("the 2 distinct codes fully match isic_3 and isic_3.1, and the "
                      "documentation names isic_4: the documented version stands", flat)
        self.assertNotIn("metadata value", card)
        self.assertEqual("isic_4", self.task("isic_version")["documented_version"])
        self.assertIn("industrycat10 from industrycat_isic (isic_4)",
                      self.card(text, "industrycat10"))
        # Division 13 and 14 are section C (manufacturing) in isic_4: group 3.
        self.assertEqual([3, None, 3, None], self.state.approved.column("industrycat10"))

    def test_a_quote_that_is_not_in_the_label_gives_the_full_match(self):
        self.script.proposals["industrycat_isic"] = documented_industry("ISIC Rev. 3")
        code, text, _asked = self.run_agent("IND", tc.TheIndustryRunTests.ANSWERS)
        self.assertEqual("done", code, text)
        card = self.card(text, "isic_version")
        # CHANGED (2026-10-04, build D2b): the line of the version on the pair
        # card; it was 'every row in scope gets "isic_3" (ISIC Revision 3)'.
        # Owner, 2026-10-04: "1 2 6 7 ... I think pretty much they are all important".
        self.assertIn('version: "isic_3" (ISIC Revision 3), set by code from the codes',
                      card)
        # CHANGED (2026-10-04, build D2b): the line "version basis: ..." folds
        # on the pair card, so the basis is read from the card with its line
        # breaks joined; the words do not change.
        # CHANGED (2026-10-26, screen layout): each note is a bullet, and a
        # short tag stands in its column with no colon (the approved NOTES
        # mockup).
        self.assertIn("basis the 2 distinct codes fully match isic_3 and isic_3.1: "
                      "the earlier version", " ".join(card.split()))
        # CHANGED (2026-10-01, B4b item 15): the test asserted the review line
        # "metadata value: No checked document names the version." on the
        # card. The card shows no review line now, so the test asserts that
        # the line is absent and that checker.json holds the metadata_value
        # finding with that message. Owner, 2026-10-01: "Can we also remove
        # the checker in the output? we dont need that".
        self.assertNotIn("metadata value:", " ".join(card.split()))
        checker = json.loads((self.attempt("isic_version")
                              / review.CHECKER_RECORD).read_text())
        self.assertTrue(any(
            str(finding.get("message")).startswith(
                "No checked document names the version.")
            for finding in checker["report"]["findings"]
            if finding.get("check") == "metadata_value"), checker["report"])
        self.assertNotIn("documented_version", self.task("isic_version"))
        # Division 13 and 14 are section C (mining) in isic_3: group 2.
        self.assertEqual([2, None, 2, None], self.state.approved.column("industrycat10"))


if __name__ == "__main__":
    unittest.main()
