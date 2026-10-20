"""The recode label rule and the code label source (build B4b, item 14).

Added (2026-10-01, B4b item 14). Owner, 2026-10-01, on the THA 2003 educat7
card: "It says no label for the source variable but it was able to fill this
up. How did it know that 1 is no education? Maybe we need a map output there
showing how those missing labels map to the labels in the questionnaire or
codebook". The spec: "When the dataset has no value label, each row carries
the label that the agent used and its source (document and page or sheet);
the runtime checks the quote; a code with no cited label stays missing. The
card shows it."

Every column, code, label, quote and page text is invented. The fill runs
on the invented GEO payload of geo_fixtures.py with its scripted runner. No
model call and no network call happen. Each rule is tested in both
directions.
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
import plan_page  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_transport  # noqa: E402
import questionnaire_extract  # noqa: E402
import section_session  # noqa: E402
import source_labels  # noqa: E402
import test_schema_catalog as catalog_tests  # noqa: E402
import test_section_fill as fill_tests  # noqa: E402
import test_variable_card as variable_cards  # noqa: E402

# The page texts of the invented documents, by (document id, page).
PAGES = {
    ("labor-form", 4): "Q7 Highest grade. 1 No schooling 2 Primary 3 Secondary",
    ("labor-form", 5): "Q8 Another invented question on another page.",
    ("layout", 1): "re_ed Education level 1 No schooling 2 Primary",
}


def texts_of(find=None):
    """The texts function of the rule: the page text, then the find texts
    of that page."""
    def texts(document_id, page):
        return [PAGES.get((document_id, page), "")] + \
            questionnaire_extract.page_texts(find, document_id, page)
    return texts


def profile(labels, kind="numeric", status="enumerated"):
    """An invented categorical profile row: code -> effective label."""
    return {"variable": "re_ed", "kind": kind, "status": status,
            "values": [{"raw_value": code, "effective_value_label": label}
                       for code, label in labels.items()]}


def recode(codes=(1, 2), column="re_ed", unmapped="missing_and_flag"):
    proposal = catalog_tests.base("educat7")
    proposal["sources"] = [catalog_tests.source(column)]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": column,
        "mapping": [{"source_codes": [code], "target": code,
                     "evidence_refs": ["e1"]} for code in codes],
        "unmapped": unmapped, "evidence_refs": ["e1"],
        "explanation": "Invented codes."}
    return proposal


def with_source(proposal, *, document="labor-form", page=4, quote=None,
                reference=None, wording="translated_to_english",
                labels=None, codes=(1, 2), column="re_ed", printed="Q7"):
    """Bind the column to an invented label source question."""
    labels = labels or {1: "No schooling", 2: "Primary"}
    proposal["questions"] = [{
        "id": "q-ed", "document_id": document, "printed_id": printed,
        "page": page, "text_en": "Highest grade", "wording": wording,
        "response_type": "single_choice",
        "options": [{"code": code, "text_en": labels[code]} for code in codes],
        "universe": None, "routing": None, "applies_if": {"always": True},
        "reference_period": None, "evidence_refs": ["e2"]}]
    proposal["bindings"] = [{
        "question_id": "q-ed", "status": "matched", "source_ids": [column],
        "code_map": [{"question_code": code, "source_id": column,
                      "stored_codes": [code]} for code in codes],
        "explanation": "Invented binding."}]
    proposal["evidence"] = proposal["evidence"] + [{
        "id": "e2", "kind": "questionnaire",
        "reference": reference or document, "page": page,
        "quote": "1 No schooling 2 Primary" if quote is None else quote}]
    return proposal


def problems(proposal, labels=None, find=None, row=None):
    observed = source_labels.observed_labels(
        row or profile(labels if labels is not None else {1: "", 2: ""}))
    return source_labels.problems(proposal, {"re_ed": observed}, texts_of(find))


class TheRuleTests(unittest.TestCase):
    """Test 1 of 3.4.6: which recodes the rule refuses."""

    def test_a_dataset_label_passes(self):
        self.assertEqual([], problems(recode(), {1: "No schooling", 2: "Primary"}))

    def test_an_unlabeled_observed_code_with_no_binding_is_refused(self):
        found = problems(recode(), {1: "No schooling", 2: ""})
        self.assertEqual(1, len(found))
        self.assertEqual(("no_label", "re_ed", ("2",)),
                         (found[0].kind, found[0].column, found[0].keys))
        self.assertEqual(("/construction/mapping/1/source_codes", "/bindings"),
                         found[0].pointers)
        self.assertEqual(
            "Stored code 2 of re_ed has no value label and no checked label "
            "source. Bind the column to the question, codebook entry or sheet "
            "row that prints them, with a quote that the runtime finds on its "
            "page, or leave the codes out of the recode and declare them "
            "missing codes. (SourceLabelError at "
            "proposal:/construction/mapping/1/source_codes,/bindings)",
            source_labels.problem_message(found))

    def test_two_codes_give_the_plural_message(self):
        found = problems(recode())
        self.assertTrue(source_labels.problem_message(found).startswith(
            "Stored codes 1, 2 of re_ed have no value label and no checked "
            "label source."))

    def test_an_unobserved_code_passes(self):
        # Code 9 has no row in the data, so it changes no row.
        self.assertEqual([], problems(recode(codes=(1, 9)), {1: "No schooling"}))

    def test_a_withheld_profile_is_not_gated(self):
        row = profile({}, status="withheld")
        self.assertIsNone(source_labels.observed_labels(row))
        self.assertEqual([], problems(recode(), row=row))

    def test_a_kept_source_recode_and_a_pad_operation_pass(self):
        kept = recode(unmapped="preserve_nonmissing_source")
        self.assertEqual([], problems(kept))
        pad = recode()
        pad["construction"] = {"strategy": "recode_or_standardize",
                               "source_id": "re_ed", "operation": "pad_full",
                               "width": 4, "width_basis": "documented",
                               "width_note": "Invented.", "evidence_refs": ["e1"],
                               "explanation": "Invented."}
        self.assertEqual([], problems(pad))

    def test_the_message_holds_no_label_and_cuts_long_codes(self):
        long_code = "A" * 30
        found = problems(recode(codes=(long_code,)),
                         row=profile({long_code: ""}, kind="string"))
        message = source_labels.problem_message(found)
        self.assertIn('"AAAAAAAA...', message)
        self.assertNotIn(long_code, message)
        labeled = with_source(recode(), quote="An invented quote nowhere.")
        message = source_labels.problem_message(problems(labeled))
        self.assertNotIn("No schooling", message)
        self.assertNotIn("Primary", message)


class TheQuoteTests(unittest.TestCase):
    """Tests 2 and 3 of 3.4.6: the quote of a code label source."""

    def test_a_quote_on_its_page_passes(self):
        self.assertEqual([], problems(with_source(recode())))

    def test_the_same_quote_on_another_page_is_not_found(self):
        found = problems(with_source(recode(), page=5))
        self.assertEqual(["quote_not_found"], [item.kind for item in found])
        self.assertEqual(("/evidence/1/quote",), found[0].pointers)
        self.assertEqual(
            "The quote of evidence e2 is not on page 5 of labor-form, so the "
            "labels of question Q7 are not checked. (SourceLabelError at "
            "proposal:/evidence/1/quote)", source_labels.problem_message(found))

    def test_a_quote_that_only_a_find_text_holds_passes(self):
        find = {"questions": [{"document_id": "labor-form", "page": 5,
                               "text_en": "Invented find text: 1 No schooling "
                                          "2 Primary", "options": []}]}
        self.assertEqual([], problems(with_source(recode(), page=5), find=find))

    def test_an_original_english_label_must_be_on_the_page_or_in_the_quote(self):
        proposal = with_source(recode(), wording="original_english",
                               labels={1: "Never went to school", 2: "Primary"},
                               quote="Q7 Highest grade.")
        self.assertEqual(["quote_not_found"],
                         [item.kind for item in problems(proposal)])
        # The other direction: the labels of the page pass.
        proposal = with_source(recode(), wording="original_english",
                               quote="Q7 Highest grade.")
        self.assertEqual([], problems(proposal))

    def test_a_translated_label_is_checked_through_its_quote(self):
        proposal = with_source(recode(), labels={1: "Kein Abschluss",
                                                 2: "Grundschule"})
        self.assertEqual([], problems(proposal))

    def test_a_label_source_with_no_quote_gives_no_fault(self):
        # CHANGED (2026-10-20, no quote rule): this test was
        # test_a_label_source_with_no_quote_is_no_checked_source and expected
        # ["no_label"]. The owner wants the page and no quote rule ("I only
        # want the page"; decision of 2026-10-20: "Yes, don't refuse"), so a
        # label source with no quote gives no fault and no flag. The schema
        # keeps the page of the question.
        found = problems(with_source(recode(), quote=""))
        self.assertEqual([], found)
        self.assertEqual({}, source_labels.flag_texts(found, "educat7"))
        # The other direction: a quote that is not on the cited page still
        # gives its fault, and a code with no label source still gives one.
        self.assertEqual(["quote_not_found"], [item.kind for item in problems(
            with_source(recode(), quote="An invented quote nowhere."))])
        unbound = recode(codes=(1, 2, 3))
        found = problems(with_source(unbound, quote=""),
                         labels={1: "", 2: "", 3: ""})
        self.assertEqual([("no_label", ("3",))],
                         [(item.kind, item.keys) for item in found])

    def test_a_sheet_label_source_passes_with_the_text_of_the_file(self):
        proposal = with_source(recode(), document="layout", page=1,
                               reference="layout:Records1-5", printed=None)
        self.assertEqual([], problems(proposal))
        found = source_labels.label_source(proposal, "re_ed", "1", "numeric")
        self.assertEqual(("No schooling", "q-ed", None, "layout", 1, "Records1-5"),
                         (found.label, found.question_id, found.printed_id,
                          found.document_id, found.page, found.sheet))

    def test_a_layout_variable_of_the_find_is_a_label_source(self):
        find = {"layout_variables": [{
            "document_id": "codebook", "page": 1, "sheet": "Layout",
            "name": "re_ed", "label": "Invented education level",
            "codes": [{"code": 1, "label": "Invented first level"},
                      {"code": 2, "label": "Invented second level"}]}]}
        proposal = with_source(recode(), document="codebook", page=1,
                               reference="codebook:Layout", printed=None,
                               quote="Invented first level")
        self.assertEqual([], problems(proposal, find=find))
        # The other direction: a quote that no layout text holds.
        proposal = with_source(recode(), document="codebook", page=1,
                               reference="codebook:Layout", printed=None,
                               quote="Invented third level")
        self.assertEqual(["quote_not_found"],
                         [item.kind for item in problems(proposal, find=find)])

    def test_a_codebook_name_and_codes_can_differ_from_the_raw_column(self):
        column = "attainment_answer"
        find = {"layout_variables": [{
            "document_id": "education-book", "page": 1, "sheet": "Education",
            "name": "education_level", "label": "Highest completed education",
            "codes": [{"code": 1, "label": "No schooling"},
                      {"code": 2, "label": "Primary"}]}]}
        proposal = with_source(
            recode(column=column), document="education-book", page=1,
            reference="education-book:Education", printed="education_level",
            column=column, wording="original_english", quote="No schooling")
        for row, link, stored in zip(proposal["construction"]["mapping"],
                                     proposal["bindings"][0]["code_map"], (10, 20)):
            row["source_codes"] = [stored]
            link["stored_codes"] = [stored]
        proposal["bindings"][0]["explanation"] = (
            "The education meaning and respondent universe identify the raw "
            "column; the documented recoding maps stored 10 and 20 to "
            "printed options 1 and 2.")
        observed = source_labels.observed_labels(profile({10: "", 20: ""}))
        profiles = {column: observed}
        texts = texts_of(find)

        self.assertEqual([], source_labels.problems(proposal, profiles, texts))
        for stored, label in ((10, "No schooling"), (20, "Primary")):
            with self.subTest(stored=stored):
                found = source_labels.label_source(
                    proposal, column, str(stored), "numeric")
                self.assertIsNotNone(found)
                self.assertEqual(
                    (label, "education_level", "education-book", 1, "Education",
                     ("e2",)),
                    (found.label, found.printed_id, found.document_id, found.page,
                     found.sheet, found.evidence_ids))

        for case in ("missing map", "wrong stored code", "unprinted option"):
            with self.subTest(case=case):
                bad = copy.deepcopy(proposal)
                links = bad["bindings"][0]["code_map"]
                if case == "missing map":
                    links.clear()
                elif case == "wrong stored code":
                    links[0]["stored_codes"] = [1]
                else:
                    links[0]["question_code"] = 99
                failures = source_labels.problems(bad, profiles, texts)
                self.assertEqual(["no_label"], [item.kind for item in failures])
                self.assertIn("10", failures[0].keys)
                self.assertIsNone(source_labels.label_source(
                    bad, column, "10", "numeric"))


class TheStoredKeyTests(unittest.TestCase):
    """Test 6 of 3.4.6: the keys did not change with the move."""

    def test_the_keys_of_one_numeric_code_agree(self):
        for value in (1, 1.0, "1.0"):
            with self.subTest(value=value):
                self.assertEqual("1", review._stored_key(value, "numeric"))
                self.assertEqual("1", source_labels.stored_key(value, "numeric"))
        self.assertEqual("1", review._stored_key(1.0))
        self.assertEqual('"A"', review._stored_key("A"))
        self.assertEqual('"A"', review._code_key("A"))
        self.assertEqual("2.5", review._stored_key("2.50", "numeric"))


def unlabeled_categories():
    """The GEO profile with no value label for Region code 3 (invented)."""
    categories = geo.geo_categories()
    for column in categories["columns"]:
        if column["variable"] == "Region":
            column["values"][2]["value_label"] = ""
            column["values"][2]["effective_value_label"] = ""
    return categories


# The text of page 1 of the invented questionnaire of the GEO fixture.
PAGE_ONE_QUOTE = "Did you work for pay last week"


class PersonLabelOverrideTests(unittest.TestCase):
    """A person's recode can proceed with a durable, visible evidence gap."""

    def proposal(self):
        proposal = recode()
        proposal["variable"] = "marital"
        return proposal

    def session(self, proposal, *, person=False, labels=None, columns=None):
        observed = source_labels.observed_labels(
            profile(labels if labels is not None else {1: "", 2: ""}))
        session = proposal_transport.ProposalDraftSession(
            expected_variable="marital",
            proposal_schema=proposal_transport.load_output_schema("marital"),
            available_columns=["re_ed"] if columns is None else columns,
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            semantic_check=lambda candidate: source_labels.problems(
                candidate, {"re_ed": observed}, texts_of()),
        )
        session.person_basis = person
        return session

    def submit(self, proposal, **kwargs):
        return self.session(proposal, **kwargs).submit(
            {"variable": "marital", "proposal": proposal})

    # CHANGED (2026-10-17, the label checks flag): the fill no longer
    # refuses the unlabeled recode. It was "a fill refuses" with
    # assertRaises(ProposalRepairRequired) and "SourceLabelError". Now the
    # fill accepts it with the flag (basis label_check), and the person's
    # revision keeps its own start. Owner 2026-10-17: the label checks flag,
    # they never block.
    FLAG = ("Codes 1 and 2 of re_ed have no value label and no cited source. "
            "The agent mapped code 1 to 1 married and code 2 to 2 never married.")

    def test_the_fill_and_the_person_both_get_the_flag_of_an_unlabeled_recode(self):
        proposal = self.proposal()
        before = copy.deepcopy(proposal)
        filled, validation = self.submit(proposal)
        self.assertEqual(before, proposal)
        self.assertEqual(proposal["construction"], filled["construction"])
        self.assertEqual("label_check",
                         validation["source_label_override"]["basis"])
        self.assertEqual({"re_ed": self.FLAG},
                         validation["source_label_override"]["flags"])
        self.assertEqual([{"affected_refs": ["re_ed"], "issue": self.FLAG,
                           "needed_evidence": source_labels.FLAG_EVIDENCE}],
                         filled["limitations"])
        accepted, validation = self.submit(proposal, person=True)
        self.assertEqual(before, proposal)
        self.assertEqual(proposal["construction"], accepted["construction"])
        override = validation["source_label_override"]
        self.assertEqual("person_instruction", override["basis"])
        self.assertEqual("no_label", override["problems"][0]["kind"])
        self.assertEqual(["1", "2"], override["problems"][0]["codes"])
        self.assertEqual(["re_ed"], accepted["limitations"][0]["affected_refs"])
        self.assertIn("Source labels could not be verified automatically",
                      accepted["limitations"][0]["issue"])
        self.assertEqual("Applied at your request. Source labels could not be "
                         "verified automatically. " + self.FLAG,
                         accepted["limitations"][0]["issue"])
        # The warning travels in the proposal as well as its receipt, so a
        # recovered receipt or a copy for rebuilt inputs cannot erase it.
        decoded, checked = proposal_transport.decode_submission(
            {"variable": "marital", "proposal": accepted},
            expected_variable="marital", available_columns=["re_ed"],
            proposal_schema=proposal_transport.load_output_schema("marital"),
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
        )
        self.assertTrue(checked["schema_valid"])
        self.assertEqual(accepted["limitations"], decoded["limitations"])

    def test_unmatched_quote_is_recorded_without_rewriting_the_citation(self):
        # CHANGED (2026-10-17, the label checks flag): the fill submission
        # was refused (assertRaises(ProposalRepairRequired)). Now it is
        # accepted with the flag. Owner 2026-10-17: the label checks flag,
        # they never block.
        proposal = with_source(self.proposal(), quote="Invented absent quotation.")
        filled, validation = self.submit(proposal)
        self.assertEqual(proposal["evidence"], filled["evidence"])
        self.assertEqual(
            ["The labels of codes 1 and 2 of re_ed come from page 4 of "
             "labor-form. Code did not find the quote on that page."],
            [item["issue"] for item in filled["limitations"]])
        self.assertEqual("label_check", validation["source_label_override"]["basis"])
        accepted, validation = self.submit(proposal, person=True)
        finding = validation["source_label_override"]["problems"][0]
        self.assertEqual("quote_not_found", finding["kind"])
        self.assertEqual(("labor-form", 4, "e2"),
                         (finding["document_id"], finding["page"], finding["evidence_id"]))
        self.assertEqual(proposal["evidence"], accepted["evidence"])

    def test_verified_evidence_or_raw_labels_need_no_override(self):
        for proposal, labels in (
                (with_source(self.proposal()), None),
                (self.proposal(), {1: "Single", 2: "Married"})):
            with self.subTest(labels=labels):
                accepted, validation = self.submit(proposal, person=True, labels=labels)
                self.assertNotIn("source_label_override", validation)
                self.assertEqual([], accepted["limitations"])

    def test_schema_and_column_checks_still_apply(self):
        for change, columns in (("domain", ["re_ed"]), (None, [])):
            proposal = self.proposal()
            if change:
                proposal.pop(change)
            with self.subTest(change=change), self.assertRaises(
                    proposal_transport.ProposalRepairRequired):
                self.submit(proposal, person=True, columns=columns)

    def test_a_later_verified_revision_removes_only_the_generated_warning(self):
        proposal = self.proposal()
        other = {"affected_refs": ["re_ed"], "issue": "Another coverage gap.",
                 "needed_evidence": "Coverage documentation."}
        proposal["limitations"].append(other)
        accepted, _ = self.submit(proposal, person=True)
        self.assertEqual(2, len(accepted["limitations"]))
        verified = with_source(accepted)
        revised, validation = self.submit(verified, person=True)
        self.assertNotIn("source_label_override", validation)
        self.assertEqual([other], revised["limitations"])

    def test_the_model_cannot_turn_on_the_override_in_its_proposal(self):
        proposal = self.proposal()
        proposal["person_basis"] = True
        with self.assertRaises(proposal_transport.ProposalRepairRequired):
            self.submit(proposal)

    def test_clearing_the_only_partial_limitation_allows_a_status_repair(self):
        accepted, _ = self.submit(self.proposal(), person=True)
        verified = with_source(accepted)
        verified["status"] = "partial"
        session = self.session(verified, person=True)
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as error:
            session.submit({"variable": "marital", "proposal": verified})
        self.assertEqual(("/status", "/limitations"), error.exception.locations)
        self.assertIn("now verified", str(error.exception))
        revised, validation = session.repair({
            "variable": "marital", "base_revision": error.exception.base_revision,
            "patch": [{"op": "replace", "path": "/status", "value": "proposed"}],
        })
        self.assertEqual("proposed", revised["status"])
        self.assertEqual([], revised["limitations"])
        self.assertNotIn("source_label_override", validation)

    def test_repair_and_code_rewrite_keep_the_warning_once(self):
        proposal = self.proposal()
        proposal.pop("domain")
        session = self.session(proposal, person=True)

        def rule(candidate):
            changed = copy.deepcopy(candidate)
            changed["construction"]["explanation"] = "Requested recode."
            return changed, None

        session.code_rule = rule
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as error:
            session.submit({"variable": "marital", "proposal": proposal})
        accepted, validation = session.repair({
            "variable": "marital", "base_revision": error.exception.base_revision,
            "patch": [{"op": "add", "path": "/domain", "value": {}}],
        })
        self.assertIn("source_label_override", validation)
        self.assertEqual(1, len(accepted["limitations"]))
        self.assertEqual("Requested recode.", accepted["construction"]["explanation"])


class TheFillGateTests(fill_tests.SectionFillCase):
    """Test 4 of 3.4.6: the rule in a scripted fill."""

    def setUp(self):
        super().setUp()
        self.build = geo.write_geo_payload(self, variables=geo.BATCH,
                                           categories=unlabeled_categories())

    def label_source_patch(self, page=1):
        """The JSON Patch that binds Region code 3 to an invented question."""
        return [
            {"op": "add", "path": "/questions/-", "value": {
                "id": "q-region", "document_id": "labor-form", "printed_id": "Q10",
                "page": page, "text_en": "In which region do you live?",
                "wording": "translated_to_english", "response_type": "single_choice",
                "options": [{"code": 3, "text_en": "Gamma"}], "universe": None,
                "routing": None, "applies_if": {"always": True},
                "reference_period": None, "evidence_refs": ["e2"]}},
            {"op": "add", "path": "/bindings/-", "value": {
                "question_id": "q-region", "status": "matched",
                "source_ids": ["Region"],
                "code_map": [{"question_code": 3, "source_id": "Region",
                              "stored_codes": [3]}],
                "explanation": "Invented binding."}},
            {"op": "add", "path": "/evidence/-", "value": {
                "id": "e2", "kind": "questionnaire", "reference": "labor-form",
                "page": page, "quote": PAGE_ONE_QUOTE}},
        ]

    def bound(self, page=1):
        """The subnatid1 recode with the label source patch applied."""
        proposal = geo.subnatid1_recode()
        for operation in self.label_source_patch(page=page):
            proposal[operation["path"].split("/")[1]].append(operation["value"])
        return proposal

    def saved(self):
        return json.loads((self.attempt("subnatid1") / "proposal.json").read_text())

    # CHANGED (2026-10-17, the label checks flag): the three tests below
    # asserted a refusal of the first submission (repair_required with the
    # SourceLabelError message, then a repair). Now the fill accepts the
    # first submission with the flag, and the code keeps the agent's
    # mapping. Owner 2026-10-17: the label checks flag, they never block.
    def test_an_unlabeled_code_is_accepted_with_a_flag(self):
        result, runners = self.fill([
            [geo.call("subnatid1", geo.subnatid1_recode())],
        ], variables=["subnatid1"], find=geo.good_find())
        self.assertEqual("accepted", runners[0].replies[0][0]["status"])
        self.assertEqual(["subnatid1"], list(result.accepted))
        saved = self.saved()
        self.assertEqual([[1], [2], [3]], [row["source_codes"] for row in
                                           saved["construction"]["mapping"]])
        self.assertEqual("3 - Gamma", saved["construction"]["mapping"][2]["target"])
        self.assertEqual(
            ["Code 3 of Region has no value label and no cited source. The "
             "agent mapped it to 3 - Gamma."],
            [item["issue"] for item in saved["limitations"]])

    def test_a_bound_label_source_is_accepted_with_no_flag(self):
        # The other direction: the source of code 3 checks, so no flag.
        result, runners = self.fill([
            [geo.call("subnatid1", self.bound())],
        ], variables=["subnatid1"], find=geo.good_find())
        self.assertEqual("accepted", runners[0].replies[0][0]["status"])
        self.assertEqual([], self.saved()["limitations"])

    def test_a_quote_on_another_page_is_accepted_with_a_flag(self):
        result, runners = self.fill([
            [geo.call("subnatid1", self.bound(page=2))],
        ], variables=["subnatid1"], find=geo.good_find())
        self.assertEqual("accepted", runners[0].replies[0][0]["status"])
        self.assertEqual(["subnatid1"], list(result.accepted))
        self.assertEqual(
            ["The labels of code 3 of Region come from page 2 of labor-form. "
             "Code did not find the quote on that page."],
            [item["issue"] for item in self.saved()["limitations"]])

    def test_leaving_the_code_out_is_accepted_and_the_code_stays_missing(self):
        proposal = geo.subnatid1_recode()
        del proposal["construction"]["mapping"][2]
        proposal["sources"][0]["missing_codes"] = [3]
        result, runners = self.fill([
            [geo.call("subnatid1", proposal)],
        ], variables=["subnatid1"], find=geo.good_find())
        self.assertEqual("accepted", runners[0].replies[0][0]["status"])
        self.assertEqual([], self.saved()["limitations"])
        saved = json.loads((self.attempt("subnatid1") / "proposal.json").read_text())
        mapped = [code for row in saved["construction"]["mapping"]
                  for code in row["source_codes"]]
        self.assertEqual([1, 2], mapped)
        self.assertEqual([3], saved["sources"][0]["missing_codes"])
        self.assertEqual("missing_and_flag", saved["construction"]["unmapped"])

    def test_a_labeled_column_passes_at_once(self):
        # The other direction: every observed Region code has a label.
        self.build = geo.write_geo_payload(self, variables=geo.BATCH)
        result, runners = self.fill(
            [[geo.call("subnatid1", geo.subnatid1_recode())]],
            variables=["subnatid1"], find=geo.good_find(), batch="b2")
        self.assertEqual("accepted", runners[0].replies[0][0]["status"])


class TheCardTests(unittest.TestCase):
    """Test 5 of 3.4.6: the row and the MAP line of a code label source."""

    def setUp(self):
        self.case = variable_cards.VariableCardTests(
            methodName="test_a_copy_shows_one_line")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)

    def unlabeled_payload(self):
        payload = self.case.shared.parent
        categories = variable_cards.categories()
        for value in categories["columns"][0]["values"][:2]:
            value["effective_value_label"] = ""
        variable_cards.write_json(payload / "categorical-profiles.json", categories)
        shared = json.loads(self.case.shared.read_text())
        shared["questionnaires"] = {"documents": [], "files": [
            {"id": "layout", "ref": "Doc/Questionnaires/Layout.xlsx"}]}
        variable_cards.write_json(self.case.shared, shared)

    def proposal(self):
        proposal = geo.subnatid1_recode()
        return with_source(proposal, document="layout", page=1,
                           reference="layout:Records1-5", printed=None,
                           column="Region",
                           labels={1: "North part", 2: "South part"})

    def card(self, root):
        lines: list[str] = []
        review.render_review(plan_page.Screen(say=lines.append), root)
        return "\n".join(lines)

    def test_the_row_and_the_map_line_name_the_source(self):
        self.unlabeled_payload()
        text = self.card(self.case.attempt(self.proposal(), name="l-1"))
        self.assertIn('1 "North part" (Layout, sheet Records1-5)', text)
        self.assertIn('2 "South part" (Layout, sheet Records1-5)', text)
        self.assertIn("labels of Region: q-ed on Layout.xlsx, sheet Records1-5 "
                      "(2 codes)", text)
        self.assertIn('3 "Gamma"', text)
        self.assertNotIn("(no label)", text)

    def test_a_labeled_column_keeps_its_labels_and_has_no_source_line(self):
        text = self.card(self.case.attempt(self.proposal(), name="l-2"))
        self.assertRegex(text, r'1 "Alpha" +-> "1 - Alpha"')
        self.assertNotIn("labels of Region", text)
        self.assertNotIn("(Layout", text)

    def test_a_printed_question_of_a_pdf_keeps_the_b1_form(self):
        self.unlabeled_payload()
        shared = json.loads(self.case.shared.read_text())
        shared["questionnaires"] = {"documents": [
            {"id": "labor-form", "ref": "Doc/Questionnaires/labor.pdf"}], "files": []}
        variable_cards.write_json(self.case.shared, shared)
        proposal = with_source(geo.subnatid1_recode(), column="Region",
                               labels={1: "North part", 2: "South part"})
        text = self.card(self.case.attempt(proposal, name="l-3"))
        self.assertIn('1 "North part" (Q7)', text)
        self.assertIn("labels of Region: Q7 on labor.pdf, page 4 (2 codes)", text)


if __name__ == "__main__":
    unittest.main()
