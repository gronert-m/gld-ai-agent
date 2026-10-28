"""The checks skip the parts that the person directed, and only them.

Added (2026-10-27, the card agent marks). Owner, 2026-10-26: "Override that!
I'm already telling you what to do. Don't add a check on what I'm saying.
I'm responsible for harmonization, not you." The decision for him, night of
2026-10-27, by his instruction "use your best judgment": a directed part
gets no count and no flag.

CHANGED (2026-10-27, do-file notes): the do-file gets no line "Coded by the
reviewer" for a directed part. Owner, 2026-10-27: "Not say or log that it
was done by me." Three tests of this file changed their assertions for it:
the owner's case, the fold of the notes and the words of each kind of part.
The do-file notes that the person asks for are in test_dofile_notes.py.

These are the tests of design section 9.1 items 1 to 6 and section 9.2
items 1, 2, 5, 6, 7, 8 and 9 (gld-designs/card-agent/DESIGN.md), at the
level of the transport, the catalog, the executor, the checker, the card
and the renderer. The whole talk path is in test_card_agent_marks.py.

Every column, code, label and value is invented, except the column name
OKUL_BITEN_K of the owner's case. No model call and no network call happen.
Each rule is tested in both directions: the directed part passes, and the
same part with no mark gets the check of before, with the same message.

The goldens notes-none-*.do are the rendered blocks of today: the script
make_note_goldens.py (night3/marks in the scratchpad of 2026-10-27) wrote
them from commit 83e3270f, before template_adapter.py changed, with the
fixtures of test_template_adapter.py, test_schema_catalog.py and
geo_fixtures.py that TheGoldenTests uses.
"""
from __future__ import annotations

import copy
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

HERE = Path(__file__).resolve().parent
for _folder in (HERE, HERE.parent, HERE.parents[1] / "readiness",
                HERE.parents[1] / "readiness" / "tests"):
    if str(_folder) not in sys.path:
        sys.path.insert(0, str(_folder))

from jsonschema import ValidationError  # noqa: E402

import checker_layer  # noqa: E402
import code_name  # noqa: E402
import geo_fixtures as geo  # noqa: E402
import plan_page  # noqa: E402
import proposal_executor as executor  # noqa: E402
import proposal_review as review  # noqa: E402
import proposal_runtime as runtime  # noqa: E402
import proposal_transport  # noqa: E402
import route_chain  # noqa: E402
import schema_catalog as catalog  # noqa: E402
import source_labels  # noqa: E402
import template_adapter as adapter  # noqa: E402
import test_route_classify_chain as chain_tests  # noqa: E402
import test_schema_catalog as catalog_tests  # noqa: E402
import test_template_adapter as adapter_tests  # noqa: E402
from test_schema_catalog import base, source  # noqa: E402
from test_template_adapter import output_schema  # noqa: E402

GOLDEN = HERE / "golden"
TALK1 = "card talk of 2026-10-27, message 1"
COLUMN = "OKUL_BITEN_K"
# The invented labels of OKUL_BITEN_K. Code 1 has no value label.
LABELS = {"2": "Primary school", "3": "Lower secondary", "4": "Upper secondary",
          "5": "Vocational school", "6": "Two-year college", "7": "University"}
NAN = float("nan")


def person_item(reference: str = TALK1, item_id: str = "person-1") -> dict:
    return {"id": item_id, "kind": "person_instruction", "reference": reference,
            "page": None, "quote": None}


def mark(proposal: dict, *paths, reference: str = TALK1) -> dict:
    """The proposal with one person_instruction item that each node at
    ``paths`` cites. A path is a tuple of keys from the proposal root."""
    proposal["evidence"].append(person_item(reference))
    for path in paths:
        node = proposal
        for key in path:
            node = node[key]
        node["evidence_refs"] = list(node.get("evidence_refs") or []) + ["person-1"]
    return proposal


ROW0 = ("construction", "mapping", 0)
WHOLE = ("construction",)


def educat7(target=1, *, unmapped="missing_and_flag", codes=range(2, 8)) -> dict:
    """The owner's case: a recode of OKUL_BITEN_K. Row 0 maps code 1."""
    proposal = base("educat7")
    proposal["sources"] = [source(COLUMN)]
    proposal["evidence"][0]["reference"] = COLUMN
    rows = [{"source_codes": [1], "target": target, "evidence_refs": ["e1"]}]
    rows += [{"source_codes": [code], "target": code, "evidence_refs": ["e1"]}
             for code in codes]
    proposal["construction"] = {
        "strategy": "recode_or_standardize", "source_id": COLUMN,
        "mapping": rows, "unmapped": unmapped, "evidence_refs": ["e1"],
        "explanation": "Each school level maps to its GLD level."}
    return proposal


def draft(variable: str, columns, *, person: bool = True, semantic=None,
          proposal=None) -> proposal_transport.ProposalDraftSession:
    proposal = proposal or base(variable)
    session = proposal_transport.ProposalDraftSession(
        expected_variable=variable,
        proposal_schema=proposal_transport.load_output_schema(variable),
        available_columns=list(columns),
        expected_input_revision=proposal["input_revision"],
        expected_shared_payload_sha256=proposal["shared_payload_sha256"],
        expected_survey_id=proposal["survey_id"], expected_row_unit="person",
        semantic_check=semantic)
    session.person_basis = person
    session.person_messages = (TALK1,) if person else ()
    return session


def refused(test: unittest.TestCase, proposal: dict, rule: str) -> None:
    """validate_proposal refuses the proposal with ``rule`` in its message."""
    with test.assertRaises(catalog.ProposalReferenceError) as caught:
        catalog.validate_proposal(proposal)
    test.assertIn(rule, str(caught.exception))


# ---------------------------------------------------------------------------
# the parts and the masked copy (design section 4.3)
# ---------------------------------------------------------------------------


class ThePartTests(unittest.TestCase):
    def test_each_cited_part_is_a_part_and_a_binding_follows_its_question(self):
        proposal = mark(catalog_tests.lstatus_routing(),
                        ("construction", "routes", 0), ("questions", 1))
        self.assertEqual(("/construction/routes/0", "/questions/1", "/bindings/1"),
                         catalog.person_parts(proposal))
        parts = catalog.person_parts(proposal)
        self.assertTrue(catalog.directed(parts, "/construction/routes/0/when/all/0"))
        self.assertTrue(catalog.directed(parts, "/bindings/1/code_map/0"))
        self.assertFalse(catalog.directed(parts, "/construction/routes/1"))
        self.assertFalse(catalog.directed(parts, "/bindings/0"))
        self.assertFalse(catalog.directed(parts, "/construction"))
        (item, pointers), = catalog.person_marks(proposal)
        self.assertEqual("person-1", item["id"])
        self.assertEqual(list(parts), pointers)

    def test_a_proposal_with_no_mark_has_no_part_and_no_mask(self):
        proposal = educat7(9)
        self.assertEqual((), catalog.person_parts(proposal))
        self.assertIs(proposal, catalog.person_masked(proposal, output_schema("educat7")))
        # An item that no part cites marks nothing.
        proposal["evidence"].append(person_item())
        self.assertEqual((), catalog.person_parts(proposal))
        self.assertEqual([], catalog.person_marks(proposal))

    def test_the_masked_copy_holds_a_stand_in_of_the_same_json_type(self):
        cases = (("educat7", 9, 1), ("educat7", 99, 1), ("educat7", "9", "9"),
                 ("educat7", None, None), ("occup_isco", "5", "00"),
                 ("industrycat_isic", "AB", "A"), ("industry_orig", " ", "x"),
                 ("age", 250, 0), ("age", "old", "old"), ("subnatid1", "9 - Other",
                                                        "9 - Other"))
        for variable, target, shown in cases:
            with self.subTest(variable=variable, target=target):
                proposal = base(variable)
                proposal["construction"] = {
                    "strategy": "recode_or_standardize", "source_id": "raw_value",
                    "mapping": [{"source_codes": [1], "target": target,
                                 "evidence_refs": ["e1"]}],
                    "unmapped": catalog.recode_unmapped_rule(variable),
                    "evidence_refs": ["e1"], "explanation": "Invented."}
                mark(proposal, ROW0)
                masked = catalog.person_masked(proposal, output_schema(variable))
                self.assertEqual(shown, masked["construction"]["mapping"][0]["target"])
                # The proposal itself keeps the target of the person.
                self.assertEqual(target, proposal["construction"]["mapping"][0]["target"])


# ---------------------------------------------------------------------------
# 9.1 items 2 to 4, 9.2 items 5 and 8: the skips and the type refusal
# ---------------------------------------------------------------------------


class TheTargetTests(unittest.TestCase):
    def test_a_directed_target_outside_the_codes_is_accepted(self):
        # 9.1 item 2 at the transport: 9 and 99 are no educat7 code.
        for target in (9, 99):
            with self.subTest(target=target):
                accepted, validation = draft("educat7", [COLUMN]).submit(
                    {"variable": "educat7", "proposal": mark(educat7(target), ROW0)})
                self.assertTrue(validation["schema_valid"])
                self.assertEqual(target, accepted["construction"]["mapping"][0]["target"])

    def test_the_same_target_with_no_mark_keeps_the_refusal_of_before(self):
        # 9.2 item 5: the target outside the codes, with the same message.
        for person in (True, False):
            with self.subTest(person=person):
                with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
                    draft("educat7", [COLUMN], person=person).submit(
                        {"variable": "educat7", "proposal": educat7(9)})
                self.assertIn("local schema", str(caught.exception))
                self.assertIn("ValidationError at proposal:/construction",
                              str(caught.exception))
                self.assertNotIn("wrong type", str(caught.exception))

    def test_a_directed_target_of_the_wrong_json_type_keeps_the_type_refusal(self):
        # 9.2 item 8: a text into a number. The refusal tells the agent to
        # ask the person how to write the value; it names no value.
        with self.assertRaises(proposal_transport.ProposalRepairRequired) as caught:
            draft("educat7", [COLUMN]).submit(
                {"variable": "educat7", "proposal": mark(educat7("nine"), ROW0)})
        text = str(caught.exception)
        self.assertIn(proposal_transport.DIRECTED_TYPE_RULE.format(
            variable="educat7", kinds="a number"), text)
        self.assertIn("Ask the person how to write the value", text)
        self.assertNotIn("nine", text)
        self.assertEqual(("/construction/mapping/0/target",), caught.exception.locations)
        self.assertEqual(["/construction/mapping/0/target"],
                         catalog.directed_type_faults(
                             mark(educat7("nine"), ROW0), output_schema("educat7")))
        # A number of the right type outside the codes is no type fault.
        self.assertEqual([], catalog.directed_type_faults(
            mark(educat7(9), ROW0), output_schema("educat7")))

    def test_the_export_check_of_a_saved_proposal_keeps_the_skip(self):
        # The export validates each approved proposal again
        # (proposal_runtime.validate_submission). A saved directed target
        # passes, and the same target with no mark is refused, as before.
        def check(proposal):
            return runtime.validate_submission(
                {"variable": "educat7", "proposal": proposal},
                expected_variable="educat7", available_columns={COLUMN},
                expected_survey_id=proposal["survey_id"], expected_row_unit="person",
                expected_input_revision=proposal["input_revision"],
                expected_shared_payload_sha256=proposal["shared_payload_sha256"],
                proposal_schema=output_schema("educat7"), approved_dependencies={},
                questionnaire_documents={})

        saved, _validation = check(mark(educat7(9), ROW0))
        self.assertEqual(9, saved["construction"]["mapping"][0]["target"])
        with self.assertRaises(proposal_transport.ProposalTransportError):
            check(educat7(9))

    def test_the_value_check_of_the_renderer_skips_a_directed_row_only(self):
        # The renderer writes a directed target, and _literal still writes
        # the Stata form.
        block = adapter_tests.render(mark(educat7(9), ROW0),
                                     column_types={COLUMN: "numeric"})
        # CHANGED (2026-10-28, readable code): the render gives the plain
        # form, so the directed target is in the line of its row. The
        # compiled form (render_compiled) keeps the assertion of before.
        self.assertIn(f"replace educat7 = 9 if {COLUMN} == 1\n", block)
        compiled = adapter_tests.render_compiled(mark(educat7(9), ROW0),
                                                 column_types={COLUMN: "numeric"})
        self.assertIn("replace `gld_result2' = 9 if", compiled)
        compiler = adapter._Compiler(
            educat7(9), available_columns=frozenset({COLUMN}), template_order={},
            approved_dependency_revisions={}, column_types={COLUMN: "numeric"})
        rows = educat7(9)["construction"]["mapping"]
        with self.assertRaises(ValidationError):
            compiler.mapping("t", COLUMN, rows, "1")
        compiler.lines.clear()
        compiler.mapping("t", COLUMN, rows, "1", directed=[0])
        self.assertTrue(compiler.lines[0].startswith("replace t = 9 if"), compiler.lines)


class TheRuleSkipTests(unittest.TestCase):
    """9.1 item 3 and 9.2 item 5: each rule skips a directed part only."""

    def age_recode(self) -> dict:
        proposal = catalog_tests.age_exact()
        proposal["construction"] = {
            "strategy": "recode_or_standardize", "source_id": "raw_value",
            "mapping": [{"source_codes": [96, 97, 98, 99], "target": 95,
                         "evidence_refs": ["e1"]}],
            "unmapped": "missing_and_flag", "evidence_refs": ["e1"],
            "explanation": "The top codes join one age."}
        return proposal

    def test_an_age_row_96_to_99_to_95(self):
        refused(self, self.age_recode(), "Exact-age normalization must preserve numeric age")
        catalog.validate_proposal(mark(self.age_recode(), ROW0))

    def two_digit(self) -> dict:
        """A 2-digit occup_isco when a 4-digit candidate of the same source
        is supported."""
        proposal = catalog_tests.classification_fallback("occup_isco", detail=2)
        selection = proposal["domain"]["source_selection"]
        selection["candidates"].append({
            "id": "raw-four-digit", "source_id": "raw_value",
            "role": "coding_candidate", "transformation": "as_documented",
            "representation": "numeric", "target_detail_digits": 4,
            "assessment": "supported", "evidence_refs": ["e1"],
            "explanation": "The invented source holds four digits."})
        return proposal

    def test_a_two_digit_classification(self):
        refused(self, self.two_digit(),
                "A more detailed supported classification candidate is available")
        catalog.validate_proposal(mark(self.two_digit(), WHOLE))
        # A mark on the row only does not lift the rule of the construction.
        refused(self, mark(self.two_digit(), ROW0),
                "A more detailed supported classification candidate is available")

    def test_a_copy_of_the_region_column_for_subnatid1(self):
        observed = source_labels.ObservedLabels(
            {"1": "Alpha", "2": "Beta", "3": "Gamma"}, "numeric")
        copied = geo.subnatid1_recode()
        copied["construction"] = {"strategy": "direct_copy", "source_id": "Region",
                                  "conversion": "lossless_string",
                                  "evidence_refs": ["e1"], "explanation": "Copy."}
        written, refusal = code_name.apply(copied, observed)
        self.assertIsNone(written)
        self.assertIn("CodeNameError", refusal[0])
        self.assertEqual((None, None), code_name.apply(mark(copied, WHOLE), observed))
        # Code does not rewrite the targets of a directed construction or a
        # directed row; it rewrites the other rows as before.
        recode = geo.subnatid1_recode(("Alpha", "Beta", "Gamma"))
        self.assertEqual(["1 - Alpha", "2 - Beta", "3 - Gamma"],
                         [row["target"] for row in code_name.written_targets(
                             recode, observed)["construction"]["mapping"]])
        self.assertIsNone(code_name.written_targets(mark(copy.deepcopy(recode), WHOLE),
                                                    observed))
        rows = code_name.written_targets(mark(copy.deepcopy(recode), ROW0), observed)
        self.assertEqual(["Alpha", "2 - Beta", "3 - Gamma"],
                         [row["target"] for row in rows["construction"]["mapping"]])

    def test_preserve_nonmissing_source(self):
        # The rule of the unmapped codes, in the catalog and in the executor.
        refused(self, educat7(unmapped="preserve_nonmissing_source"),
                "The recode keeps a code with no mapping row")
        directed = mark(educat7(unmapped="preserve_nonmissing_source", codes=(2, 3)),
                        WHOLE)
        catalog.validate_proposal(directed)
        before = {COLUMN: [1.0, 2.0, 5.0, NAN]}
        result = executor.execute_variable(directed, before,
                                           column_types={COLUMN: "numeric"})
        # Code 5 has no row, so it keeps the number 5, as the Stata block.
        self.assertEqual([1, 2, 5.0, None], result.result.after["educat7"])
        with self.assertRaises(executor.ProposalExecutionError) as caught:
            plain = educat7(unmapped="preserve_nonmissing_source", codes=(2, 3))
            executor.execute_variable(plain, before, column_types={COLUMN: "numeric"})
        self.assertIn("failed local validation", str(caught.exception))
        # industry_orig keeps the rule of its schema, as before.
        self.assertEqual("preserve_nonmissing_source",
                         catalog.recode_unmapped_rule("industry_orig"))

    def binding(self) -> dict:
        """lstatus routes whose binding of Q1 maps the question code 3, which
        Q1 does not print."""
        proposal = catalog_tests.lstatus_routing()
        proposal["bindings"][0]["code_map"].append(
            {"question_code": 3, "source_id": "q1", "stored_codes": [3]})
        return proposal

    def test_a_directed_binding_to_a_code_that_the_question_does_not_print(self):
        # 9.1 item 4: the binding follows the mark of its question record.
        refused(self, self.binding(), "The code map names a code that the question does not print")
        catalog.validate_proposal(mark(self.binding(), ("questions", 0)))

    def route(self) -> dict:
        proposal = catalog_tests.lstatus_routing()
        proposal["construction"]["routes"][0]["when"]["all"][0]["value"] = 3
        return proposal

    def test_a_directed_route_that_tests_such_a_code(self):
        refused(self, self.route(), "Unknown questionnaire response code in a condition")
        catalog.validate_proposal(mark(self.route(), ("construction", "routes", 0)))

    # CHANGED (2026-10-27, check audit): the test asserted that step_problems
    # skips the refusal of a directed route and keeps it for the others, and
    # that a step with no column stops a directed route. The audit removed
    # step_problems (item PC-03, owner: "checks flag, never block"): the card
    # flags a step above the limit, and the steps of directed routes get the
    # same count with no flag mark. A step with no column keeps its flag.
    def test_the_data_step_flag_skips_a_directed_route(self):
        rows = chain_tests.step_rows(100, 100, 100, 3)

        def lines(proposal, columns=rows):
            counts = route_chain.step_counts(proposal, columns)
            return " ".join(" ".join(review.chain_step_lines(
                plan_page.Screen(say=lambda _line: None), proposal,
                {"diagnostics": {"chain_steps": counts}})).split())

        plain = lines(chain_tests.data_chain_proposal())
        self.assertIn("3 of the 100 people outside the condition answered (3.0%), "
                      "above 2%", plain)
        directed = mark(chain_tests.data_chain_proposal(), WHOLE)
        shown = lines(directed)
        self.assertNotIn("above 2%", shown)
        self.assertIn("answered anyway: 3 of the 100 people outside the condition "
                      "(3.0%)", shown)
        # A step with no column keeps its flag on a directed route.
        self.assertIn("no column of a question is in the data",
                      lines(directed, {"e1": rows["e1"]}))

    def test_the_alias_of_the_column_with_the_gld_name(self):
        # The input guard: the assembled data holds a column educat7. A
        # directed construction gets the alias educat7_src; the guard stays.
        columns = [COLUMN, "educat7"]
        accepted, _validation = draft("educat7", columns).submit(
            {"variable": "educat7", "proposal": mark(educat7(), WHOLE)})
        self.assertEqual([{"source_id": "educat7", "name": "educat7_src"}],
                         accepted["preserve_and_compare"]["preserved_names"])
        before = {COLUMN: [1.0, 2.0], "educat7": [9.0, 9.0]}
        result = executor.execute_variable(accepted, before,
                                           column_types={COLUMN: "numeric",
                                                         "educat7": "numeric"})
        self.assertEqual([9.0, 9.0], result.result.after["educat7_src"])
        self.assertEqual([1, 2], result.result.after["educat7"])
        # A row mark is no construction mark: no alias, and the guard stops
        # the execution as before.
        accepted, _validation = draft("educat7", columns).submit(
            {"variable": "educat7", "proposal": mark(educat7(), ROW0)})
        self.assertEqual([], accepted["preserve_and_compare"]["preserved_names"])
        with self.assertRaises(executor.ProposalExecutionError) as caught:
            executor.execute_variable(accepted, before,
                                      column_types={COLUMN: "numeric", "educat7": "numeric"})
        self.assertIn("must be preserved under an approved alias", str(caught.exception))


# ---------------------------------------------------------------------------
# 9.1 item 1 and 9.2 items 1 and 2: the label flag
# ---------------------------------------------------------------------------


def observed_okul(unlabeled=("1",)) -> source_labels.ObservedLabels:
    labels = {key: ("" if key in unlabeled else LABELS.get(key, "Other"))
              for key in ("1", *LABELS)}
    return source_labels.ObservedLabels(labels, "numeric")


def label_session(*, person: bool, unlabeled=("1",)):
    profiles = {COLUMN: observed_okul(unlabeled)}
    return draft("educat7", [COLUMN], person=person,
                 semantic=lambda proposal: source_labels.problems(
                     proposal, profiles, lambda _document, _page: []))


def label_flags(proposal) -> list[str]:
    return [item["issue"] for item in proposal["limitations"]
            if item["needed_evidence"] == source_labels.FLAG_EVIDENCE]


class TheLabelFlagTests(unittest.TestCase):
    def test_the_owners_case_gets_no_flag(self):
        # 9.1 item 1 at the transport: one submission, no label limitation.
        accepted, validation = label_session(person=True).submit(
            {"variable": "educat7", "proposal": mark(educat7(), ROW0)})
        self.assertEqual([], label_flags(accepted))
        self.assertNotIn("source_label_override", validation)

    def test_the_same_mapping_from_a_fill_keeps_the_flag(self):
        # 9.2 item 1: a fill has no person, so the flag stays, with "The
        # agent mapped".
        accepted, _validation = label_session(person=False).submit(
            {"variable": "educat7", "proposal": educat7()})
        flag, = label_flags(accepted)
        self.assertTrue(flag.startswith("Code 1 of OKUL_BITEN_K has no value label"))
        self.assertIn("The agent mapped it to 1", flag)
        self.assertNotIn(proposal_transport.SOURCE_LABEL_PERSON_NOTE.strip(), flag)

    def test_only_the_agent_row_gets_the_flag(self):
        # 9.2 item 2: codes 1 and 2 have no label. The person directed code
        # 1; code 2 is the choice of the agent.
        accepted, _validation = label_session(person=True, unlabeled=("1", "2")).submit(
            {"variable": "educat7", "proposal": mark(educat7(), ROW0)})
        flag, = label_flags(accepted)
        self.assertTrue(flag.startswith("Code 2 of OKUL_BITEN_K has no value label"), flag)
        self.assertNotIn("Code 1", flag)
        self.assertIn("The agent mapped it to 2", flag)
        self.assertNotIn("Applied at your request", flag)

    def test_a_talk_proposal_with_no_mark_keeps_the_person_note(self):
        # The other direction: the flag of a talk proposal with no mark is
        # the flag of before.
        accepted, _validation = label_session(person=True).submit(
            {"variable": "educat7", "proposal": educat7()})
        flag, = label_flags(accepted)
        self.assertTrue(flag.startswith(proposal_transport.SOURCE_LABEL_PERSON_NOTE))


# ---------------------------------------------------------------------------
# 9.1 items 2 and 6 and 9.2 item 6: the checker (design section 4.4)
# ---------------------------------------------------------------------------


def checker_run(proposal: dict, values: list, codes: list) -> checker_layer.Run:
    before = {COLUMN: codes}
    after = {COLUMN: codes, proposal["variable"]: values}
    return checker_layer.Run(proposal["variable"], before, after, proposal, {})


class TheCheckerTests(unittest.TestCase):
    CODES = [1.0, 2.0, 1.0, 8.0, 3.0]
    VALUES = [9, 2, 9, 8, "x"]

    def domain(self, proposal) -> dict:
        run = checker_run(proposal, self.VALUES, self.CODES)
        checker_layer._type_domain(run, checker_layer.contract("educat7")["$defs"]["value"])
        finding, = [item for item in run.findings if item["check"] == "type_domain"]
        return finding

    def test_type_domain_counts_the_type_rows_on_every_row_only(self):
        # 9.1 item 2: rows 0 and 2 come from the directed row (code 1 to 9),
        # so their 9 counts no domain row. Row 3 is the agent's 8, and row 4
        # is a text, a type fault.
        marked = self.domain(mark(educat7(9), ROW0))
        self.assertEqual("fail", marked["status"])
        self.assertEqual({"affected_rows": 2, "type_rows": 1, "codes_rows": 1},
                         marked["metrics"])
        self.assertEqual([True, False, True, False, False],
                         checker_run(mark(educat7(9), ROW0), self.VALUES,
                                     self.CODES).directed_rows)

    def test_the_counts_with_no_mark_are_the_counts_of_before(self):
        # 9.2 item 6: three values outside the codes and one type fault.
        plain = self.domain(educat7(9))
        self.assertEqual({"affected_rows": 4, "type_rows": 1, "codes_rows": 3},
                         plain["metrics"])
        self.assertEqual([False] * 5,
                         checker_run(educat7(9), self.VALUES, self.CODES).directed_rows)
        # An item that no part cites changes no count.
        unused = educat7(9)
        unused["evidence"].append(person_item())
        self.assertEqual(plain, self.domain(unused))

    def test_a_directed_construction_gets_no_unmapped_review(self):
        def findings(proposal):
            run = checker_run(proposal, [1, 2, 1, None, 3], self.CODES)
            run.scope_states = [True] * run.n
            checker_layer._mapping(run, run.scope_states)
            return [item["check"] for item in run.findings]

        self.assertIn("unmapped_codes", findings(educat7(codes=(2, 3))))
        self.assertNotIn("unmapped_codes", findings(mark(educat7(codes=(2, 3)), WHOLE)))
        # A row mark keeps the review of the other codes.
        self.assertIn("unmapped_codes", findings(mark(educat7(codes=(2, 3)), ROW0)))

    def test_the_content_view_blanks_the_directed_rows_only(self):
        run = checker_run(mark(educat7(9), ROW0), self.VALUES, self.CODES)
        with run.content_view():
            self.assertEqual([None, 2, None, 8, "x"], run.values)
        self.assertEqual(self.VALUES, run.values)
        plain = checker_run(educat7(9), self.VALUES, self.CODES)
        with plain.content_view():
            self.assertIs(plain.values, plain.after["educat7"])


# ---------------------------------------------------------------------------
# a mark never makes a content finding worse (checker_layer._content_checks)
# ---------------------------------------------------------------------------


class TheNeverWorseTests(unittest.TestCase):
    """Some content checks count a blank as a fault. In the content view, a
    directed row is blank, so these checks get the findings of the same
    values with no mark. Each check is tested in both directions: correct
    values keep their pass with a mark, and a real fault keeps its finding,
    with the count of no mark. Every household, identifier and answer is
    invented."""

    @staticmethod
    def heads(values, *paths) -> dict:
        import test_household_head as household
        from test_checker_layer import context, finding
        source_columns, columns = household.people_columns()
        proposal = household.relationharm_recode()
        if paths:
            mark(proposal, *paths)
        after = {**source_columns, **columns, "relationharm": list(values)}
        report = checker_layer.check_result(
            "relationharm", dict(source_columns), after, proposal=proposal,
            context=context(len(values), approved_columns=sorted(columns)))
        return finding(report, "household_heads")

    def test_a_directed_head_row_keeps_the_pass_of_the_head_check(self):
        import test_household_head as household
        plain = self.heads(household.EXPECTED)
        self.assertEqual(("pass", 0), (plain["status"], plain["metrics"]["affected_households"]))
        # Row 0 maps the head code 1. Row 5 maps code 6, and the rule made
        # the one person with code 6 the head of a household.
        for path in (ROW0, ("construction", "mapping", 5), WHOLE):
            self.assertEqual(plain, self.heads(household.EXPECTED, path), path)

    # CHANGED (2026-10-27, check audit): household_heads gives review with its
    # count, and the test asserted "fail" (item CF-09, owner: "checks flag,
    # never block"). The never-worse rule that the test proves does not
    # change: the plain finding stays with a mark.
    def test_a_real_second_head_still_counts_with_a_mark(self):
        import test_household_head as household
        values = list(household.EXPECTED)
        values[1] = 1  # a second head in household a, a row of code 2
        plain = self.heads(values)
        self.assertEqual(("review", 1), (plain["status"], plain["metrics"]["affected_households"]))
        self.assertEqual(plain, self.heads(values, ("construction", "mapping", 5)))
        # A mark on the row of the fault: the view is worse (more households
        # with no head), so the plain finding stays.
        self.assertEqual(plain, self.heads(values, ("construction", "mapping", 1)))
        # A whole mark: in the view no household has a value, and such a
        # household does not count. The view is better, so it stays.
        whole = self.heads(values, WHOLE)
        self.assertEqual(("pass", 0), (whole["status"], whole["metrics"]["affected_households"]))

    @staticmethod
    def hhid(values, *, marked: bool) -> dict:
        from test_checker_layer import context
        proposal = base("hhid")
        proposal["sources"] = [source("HHNO")]
        proposal["construction"] = {"strategy": "direct_copy", "source_id": "HHNO",
                                    "conversion": "lossless_string",
                                    "evidence_refs": ["e1"], "explanation": "Copy."}
        if marked:
            mark(proposal, WHOLE)
        before = {"HHNO": list(values)}
        report = checker_layer.check_result(
            "hhid", before, {**before, "hhid": list(values)}, proposal=proposal,
            context=context(len(values), household_keys=["HHNO"]))
        return {item["check"]: (item["status"], item["metrics"].get("affected_rows"))
                for item in report["findings"]
                if item["check"] in ("identifier_missing", "identifier_blank")}

    def test_a_directed_hhid_copy_keeps_the_pass_of_the_blank_check(self):
        plain = self.hhid(["a", "a", "b", "c"], marked=False)
        self.assertEqual({"identifier_missing": ("pass", 0),
                          "identifier_blank": ("pass", 0)}, plain)
        self.assertEqual(plain, self.hhid(["a", "a", "b", "c"], marked=True))

    # CHANGED (2026-10-27, check audit): identifier_blank gives review with its
    # count, and the test asserted "fail" (item CF-10, owner: "checks flag,
    # never block"). The never-worse rule of the test does not change.
    def test_a_real_blank_hhid_still_counts_with_a_mark(self):
        plain = self.hhid(["a", "", "b", "c"], marked=False)
        self.assertEqual({"identifier_missing": ("review", 1),
                          "identifier_blank": ("review", 1)}, plain)
        self.assertEqual(plain, self.hhid(["a", "", "b", "c"], marked=True))

    @staticmethod
    def coverage(work, values, *, marked: bool) -> dict:
        import test_skip_aware_routes as routes
        proposal = routes.skip_proposal(("WORK",))
        proposal["construction"]["routes"] = [
            routes.route({"any": [routes.eq("WORK", 1),
                                  {"unresolved": True,
                                   "reason": "The work answer needs a reviewed rule."}]},
                         1, "Worked."),
            routes.route({"always": True}, 3, "Did not work."),
        ]
        if marked:
            mark(proposal, WHOLE)
        from test_checker_layer import finding
        return finding(routes.check(proposal, {"work": work}, values), "eligible_coverage")

    def test_a_directed_lstatus_keeps_the_pass_of_the_coverage(self):
        work = [1] * 19 + [None]
        plain = self.coverage(work, [1] * 19 + [None], marked=False)
        self.assertEqual("pass", plain["status"])
        self.assertEqual(plain, self.coverage(work, [1] * 19 + [None], marked=True))

    def test_a_real_low_coverage_keeps_its_review_with_a_mark(self):
        work = [1] * 18 + [None, None]
        plain = self.coverage(work, [1] * 18 + [None, None], marked=False)
        self.assertEqual(("review", 90.0, 2), (plain["status"],
                                              plain["metrics"]["coverage_percent"],
                                              plain["metrics"]["unclassified_rows"]))
        self.assertEqual(plain, self.coverage(work, [1] * 18 + [None, None], marked=True))

    def test_the_view_still_wins_when_it_is_better(self):
        # A check that reads a value: the view drops the fail of a directed
        # value. A check that counts a blank: the plain pass stays. A check
        # that only the view gives is dropped. A check that the view does not
        # give keeps a plain pass and drops a plain fail.
        def item(check, status, **metrics):
            return {"check": check, "status": status, "message": "Invented.",
                    "metrics": metrics}

        viewed = [item("new_pass", "pass"), item("heads", "fail", affected_households=4),
                  item("codes", "pass", affected_rows=0), item("new_review", "review")]
        plain = [item("codes", "fail", affected_rows=2),
                 item("heads", "pass", affected_households=0),
                 item("only_plain_fail", "fail", affected_rows=1),
                 item("only_plain_pass", "pass")]
        self.assertEqual([viewed[2], plain[1], plain[3]],
                         checker_layer._never_worse(viewed, plain))
        # The same status: the smaller count stays, and a tie keeps the
        # plain findings.
        self.assertEqual([plain[0]], checker_layer._never_worse(
            [item("codes", "fail", affected_rows=3)], [plain[0]]))
        self.assertEqual([plain[0]], checker_layer._never_worse(
            [item("codes", "fail", affected_rows=2, rows=9)], [plain[0]]))
        self.assertEqual([item("codes", "fail", affected_rows=1)], checker_layer._never_worse(
            [item("codes", "fail", affected_rows=1)], [plain[0]]))
        # With no directed row, the checks run one time on the real values.
        calls = []
        run = checker_run(educat7(9), TheCheckerTests.VALUES, TheCheckerTests.CODES)
        checker_layer._content_checks(run, lambda current: calls.append(list(current.values)))
        self.assertEqual([TheCheckerTests.VALUES], calls)
        calls.clear()
        run = checker_run(mark(educat7(9), ROW0), TheCheckerTests.VALUES, TheCheckerTests.CODES)
        checker_layer._content_checks(run, lambda current: calls.append(list(current.values)))
        self.assertEqual([[None, 2, None, 8, "x"], TheCheckerTests.VALUES], calls)


# ---------------------------------------------------------------------------
# the attempt of a card: the real executor, checker, card and block
# ---------------------------------------------------------------------------


def write_json(path: Path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, sort_keys=True, indent=2) + "\n", encoding="utf-8")


def pointer(path: Path, ref: str | None = None) -> dict:
    return {"ref": ref or path.name,
            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}


def profile(column: str, labels: dict, kind: str = "numeric") -> dict:
    return {"variable": column, "kind": kind, "status": "enumerated",
            "values": [{"raw_value": f"{code}.0" if kind == "numeric" else code,
                        "effective_value_label": label}
                       for code, label in labels.items()]}


class AttemptCase(unittest.TestCase):
    """One checked attempt of an invented survey, as the run writes it
    (the steps of test_variable_card.VariableCardTests.attempt)."""

    CATEGORIES = {"columns": [
        profile(COLUMN, {"1": "", **LABELS}),
        profile("Region", {"1": "Alpha", "2": "Beta", "3": "Gamma", "99": "Other"})]}
    TYPES = {COLUMN: "numeric", "Region": "numeric"}

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.harmonization = Path(self.temporary.name) / "Work" / "harmonization"
        payload = self.harmonization / "payloads" / ("e" * 64)
        write_json(payload / "categorical-profiles.json", self.CATEGORIES)
        write_json(payload / "shared-section.json", {
            "survey": {"id": "SYNTHETIC_SCHEMA_EXAMPLE"},
            "categorical_profiles": {"ref": "categorical-profiles.json"},
            "questionnaires": {"documents": [], "files": []}})
        self.shared = payload / "shared-section.json"

    def attempt(self, proposal: dict, before: dict, *, name: str = "a-1",
                context: dict | None = None) -> Path:
        variable = proposal["variable"]
        root = self.harmonization / "variables" / variable / "attempts" / name
        write_json(root / "task.json", {
            "schema_version": "1.0", "variable": variable, "attempt_id": name,
            "shared_payload": pointer(self.shared, self.shared.relative_to(
                self.harmonization).as_posix())})
        write_json(root / "proposal.json", proposal)
        write_json(root / "acceptance.json", {
            "schema_version": "1.0", "status": "accepted", "variable": variable,
            "proposal": pointer(root / "proposal.json"),
            "validation": {"schema_valid": True},
            "accepted_at_utc": "2026-10-27T12:00:00+00:00"})
        rows = len(next(iter(before.values())))
        before = {**before, "hhid": list(range(1, rows + 1)), "pid": [1] * rows}
        runtime_executor = executor.VariableRuntimeExecutor(
            proposal, before, column_types=self.TYPES,
            categorical_profiles=self.CATEGORIES)
        checked = runtime.run_submission(
            {"variable": variable, "proposal": proposal},
            expected_variable=variable, before=before, available_columns=set(before),
            expected_survey_id=proposal["survey_id"], expected_row_unit="person",
            expected_input_revision=proposal["input_revision"],
            expected_shared_payload_sha256=proposal["shared_payload_sha256"],
            proposal_schema=output_schema(variable), approved_dependencies={},
            questionnaire_documents={},
            checker_context={
                "actual_revision": copy.deepcopy(proposal["input_revision"]),
                "row_keys": ["hhid", "pid"],
                "row_key_receipt": {
                    "input_revision": copy.deepcopy(proposal["input_revision"]),
                    "row_keys": ["hhid", "pid"], "row_count": rows},
                "approved_columns": [], **(context or {})},
            executor=runtime_executor, column_types=self.TYPES)
        review.persist_checked_attempt(
            root, checked, execution_display=runtime_executor.last_execution.display)
        return root

    @staticmethod
    def card(root: Path) -> list[str]:
        lines: list[str] = []
        review.render_review(plan_page.Screen(say=lines.append, ask=lambda _p: None), root)
        return lines


def the_tur_proposal() -> dict:
    """The owner's case after the transport: the directed row, no flag."""
    accepted, _validation = label_session(person=True).submit(
        {"variable": "educat7", "proposal": mark(educat7(), ROW0)})
    return accepted


class TheOwnersCaseTests(AttemptCase):
    BEFORE = {COLUMN: [1.0, 2.0, 1.0, 3.0, 7.0, NAN]}

    def test_the_card_and_the_block_of_the_owners_case(self):
        # 9.1 item 1: LOGIC shows "set by you" on the row of code 1, NOTES
        # has no flag, the checker has no limitations review, and the block
        # names no person.
        # CHANGED (2026-10-27, do-file notes): the block holds no line
        # "Coded by the reviewer". The test asserted that line before the
        # code. Owner, 2026-10-27: "don't do that coded by the reviewer
        # instructions on a card, please... Not say or log that it was done
        # by me."
        root = self.attempt(the_tur_proposal(), self.BEFORE)
        lines = self.card(root)
        text = "\n".join(lines)
        row = next(line for line in lines if re.match(r"\s+1 \(no label\)", line))
        self.assertTrue(row.rstrip().endswith("-> 1 (no education)  set by you"), row)
        self.assertEqual(1, text.count(review.DIRECTED_WORDS))
        self.assertNotIn("no value label", text)
        self.assertNotIn("limit", text)
        checker = json.loads((root / review.CHECKER_RECORD).read_text())
        self.assertNotIn("limitations", [item["check"] for item in
                                         checker["report"]["findings"]])
        block = (root / review.RENDERED_BLOCK).read_text(encoding="utf-8")
        for words in ("reviewer", "Coded by", "card talk", "by you", "person"):
            self.assertNotIn(words, block)
        self.assertNotIn("* Note:", block)
        # CHANGED (2026-10-28, readable code): a new execution writes the
        # plain form, so the code starts with the head line of the recode.
        # The test asserted the first tempvar line of the compiled form. It
        # still proves that no note line comes before the code.
        # CHANGED (2026-10-28, readable export): a recode has no comment, so
        # the code starts with the confirm line. The test asserted the line
        # "* educat7 from <column>: a code with no row stays missing". Owner,
        # 2026-10-28: "Ok pls dont sound AI like this one is so bas: a code
        # with no row stays missing."
        self.assertEqual("\tconfirm new variable educat7", block.splitlines()[1], block)

    def test_the_same_card_with_no_mark_has_no_words_and_no_note(self):
        # The other direction: an agent proposal of the same mapping.
        proposal, _validation = label_session(person=False).submit(
            {"variable": "educat7", "proposal": educat7()})
        lines = self.card(self.attempt(proposal, self.BEFORE))
        text = "\n".join(lines)
        self.assertNotIn(review.DIRECTED_WORDS, text)
        self.assertIn("Code 1 of OKUL_BITEN_K has no value label", " ".join(text.split()))
        block = (self.harmonization / "variables" / "educat7" / "attempts" / "a-1"
                 / review.RENDERED_BLOCK).read_text(encoding="utf-8")
        self.assertNotIn("Coded by the reviewer", block)
        self.assertIn("* Note: Code 1 of OKUL_BITEN_K has no value label", block)

    def test_the_styled_words_are_dim_and_carry_no_flag_color(self):
        root = self.attempt(the_tur_proposal(), self.BEFORE)
        screen = plan_page.Screen(say=lambda _line: None, ask=lambda _p: None)
        screen.styled = True
        found = review._set_by_you(screen, ["-> 1 No education"])
        self.assertEqual(["-> 1 No education  " + screen.c("dim", review.DIRECTED_WORDS)],
                         found)
        for color in ("y", "r", "g"):
            self.assertNotIn(screen.c(color, review.DIRECTED_WORDS), found[0])
        self.assertTrue(root.is_dir())

    def test_a_directed_result_with_a_content_finding_stays_approvable(self):
        # 9.1 item 6: a content check reads the content view.
        # CHANGED (2026-10-27, check audit): the content check of this test
        # was geography_codes, which the check audit removed, because no
        # caller supplies its context key. The test now adds an invented
        # content check of the same form (lookup_codes) to the geography
        # handler. The assertions do not change.
        import specialized_checks  # noqa: PLC0415

        known = ["1 - Alpha", "2 - Beta", "3 - Gamma"]
        real = specialized_checks.HANDLERS["geography"]

        def with_lookup(run):
            real(run)
            run.count("lookup_codes",
                      sum(not checker_layer.missing(value) and value not in known
                          for value in run.values),
                      "An invented content check of the test.")

        handlers = mock.patch.dict(specialized_checks.HANDLERS, {"geography": with_lookup})
        handlers.start()
        self.addCleanup(handlers.stop)
        lookup = {}
        before = {"Region": [1.0, 2.0, 3.0, 99.0]}
        rows = geo.subnatid1_recode(("1 - Alpha", "2 - Beta", "3 - Gamma", "99 - Other"))
        rows["construction"]["mapping"][3]["source_codes"] = [99]
        plain = self.attempt(copy.deepcopy(rows), before, name="a-1", context=lookup)
        directed = self.attempt(mark(rows, ("construction", "mapping", 3)), before,
                                name="a-2", context=lookup)

        def finding(root):
            report = json.loads((root / review.CHECKER_RECORD).read_text())
            return next(item for item in report["report"]["findings"]
                        if item["check"] == "lookup_codes"), report["status"]

        (found, status) = finding(plain)
        self.assertEqual(("fail", 1), (found["status"], found["metrics"]["affected_rows"]))
        self.assertEqual("fail", status)
        (found, status) = finding(directed)
        self.assertEqual(("pass", 0), (found["status"], found["metrics"]["affected_rows"]))
        # [a] stays open: the card offers it for pass and review.
        self.assertIn(status, ("pass", "review"))
        self.assertIn("Ready for your decision", "\n".join(self.card(directed)))


# ---------------------------------------------------------------------------
# 9.1 item 2 on the card: a directed target outside the codes has no count
# line and no flag (proposal_review.directed_other_rows)
# ---------------------------------------------------------------------------

NUMBER_ROW = re.compile(r"^\s*(?P<label>\S.*?)\s+(?P<count>[\d,]+)\s+(?P<share>\d+\.\d)%$")


def number_rows(lines, label: int = 0) -> dict[str, tuple[int, str]]:
    """The label, the count and the share of each table row of NUMBERS.
    ``label`` is the width of the label column of a whole card."""
    found = {}
    for line in lines:
        matched = NUMBER_ROW.match(review._ESCAPE.sub("", line)[label:])
        if matched:
            found[matched["label"]] = (int(matched["count"].replace(",", "")),
                                       matched["share"])
    return found


def type_domain_record(affected: int) -> dict:
    """A checker record with one type_domain finding (counts only)."""
    metrics = {"affected_rows": affected, **({"codes_rows": affected} if affected else {})}
    return {"status": "review" if affected else "pass", "report": {"findings": [
        {"check": "type_domain", "status": "review" if affected else "pass",
         "metrics": metrics}]}}


class TheOutsideCodesCardTests(AttemptCase):
    """Rows 0 and 2 hold code 1 of OKUL_BITEN_K. The person codes it as 9,
    which is not a GLD code. The values and the codes are invented."""

    BEFORE = {COLUMN: [1.0, 2.0, 1.0, 3.0, 7.0, NAN]}

    def test_a_directed_target_outside_the_codes_shows_no_count_and_no_flag(self):
        root = self.attempt(mark(educat7(9), ROW0), self.BEFORE)
        checker = json.loads((root / review.CHECKER_RECORD).read_text())
        domain = next(item for item in checker["report"]["findings"]
                      if item["check"] == "type_domain")
        self.assertEqual(("pass", {"affected_rows": 0}),
                         (domain["status"], domain["metrics"]))
        lines = self.card(root)
        text = "\n".join(lines)
        self.assertNotIn("Unexpected", text)
        self.assertNotIn("not a GLD code", text)
        self.assertNotIn("outside the GLD codes", text)
        rows = number_rows(lines, review.CARD_LABEL)
        # The two rows stay in the table, so it adds up to the people
        # asked, and the row names the person with no flag.
        self.assertEqual((2, "33.3"), rows["Other values (set by you)"])
        self.assertEqual(6, sum(count for count, _share in rows.values()))
        self.assertNotIn("FAIL", text)
        self.assertIn("Ready for your decision", text)

    def test_the_styled_card_has_no_failure_color(self):
        import plan_fixtures as fx
        root = self.attempt(mark(educat7(9), ROW0), self.BEFORE)
        held = {key: value for key, value in os.environ.items()
                if key not in ("GLD_PLAIN", "GLD_THEME")}
        held["GLD_GLYPHS"] = "unicode"
        with mock.patch.dict(os.environ, held, clear=True):
            stream = fx.Capture(tty=True)
            screen = plan_page.Screen(stream=stream, ask=lambda _p: None)
            review.render_review(screen, root)
        styled = stream.getvalue()
        self.assertNotIn(screen.c("r", screen.marks["fail"]), styled)
        self.assertNotIn("\x1b[31m", styled)
        row = next(line for line in styled.splitlines() if "Other values (set by you)" in line)
        self.assertNotIn("\x1b[33m", row)
        self.assertNotIn("Unexpected", styled)

    def test_the_same_values_from_an_agent_copy_keep_the_count_and_the_flag(self):
        # The other direction: an agent copy gives the same 9 in rows 2 and 3.
        proposal = base("educat7")
        proposal["sources"] = [source(COLUMN)]
        proposal["evidence"][0]["reference"] = COLUMN
        proposal["construction"] = {
            "strategy": "direct_copy", "source_id": COLUMN, "conversion": "identity",
            "evidence_refs": ["e1"], "explanation": "Copy the invented column."}
        root = self.attempt(proposal, {COLUMN: [1.0, 2.0, 9.0, 9.0, 3.0, NAN]})
        screen = plan_page.Screen(say=lambda _line: None, ask=lambda _p: None)
        lines = self.card(root)
        text = "\n".join(lines)
        self.assertEqual((2, "33.3"), number_rows(lines, review.CARD_LABEL)["Other values (not a GLD code)"])
        self.assertNotIn("Other values (set by you)", text)
        self.assertNotIn(review.DIRECTED_WORDS, text)
        self.assertIn(f"{screen.marks['flag']} Unexpected educat7 values: 2 rows", text)

    def test_a_mixed_route_card_counts_only_the_agent_rows(self):
        # Route 0 is directed to 9. The checker record says that 1 of the 3
        # values outside the codes is not from a directed part.
        import route_fixtures
        screen = plan_page.Screen(say=lambda _line: None)
        routes = route_fixtures.educat7_routes()
        routes["construction"]["routes"][0]["assign"]["value"] = 9
        labels = [item["label"] for item in
                  checker_layer.contract("educat7")["x-gld"]["value_labels"]]
        distribution = [{"code": code, "label": label, "rows": 1, "percent": 10.0}
                        for code, label in enumerate(labels, start=1)]
        distribution.append({"code": None, "label": "Missing", "rows": 0, "percent": 0.0})
        result = {"summary": {"total_rows": 10, "unexpected_rows": 3,
                              "distribution": distribution}, "diagnostics": {}}
        marked = mark(copy.deepcopy(routes), ("construction", "routes", 0))
        lines = review.route_number_lines(screen, marked, result, type_domain_record(1))
        rows = number_rows(lines)
        self.assertEqual(1, rows["Other values (not a GLD code)"][0])
        self.assertEqual(2, rows["Other values (set by you)"][0])
        self.assertIn(f"{screen.marks['flag']} Unexpected educat7 values: 1 row", lines)
        # With no mark, the same result keeps the lines of before.
        lines = review.route_number_lines(screen, routes, result, type_domain_record(3))
        rows = number_rows(lines)
        self.assertEqual(3, rows["Other values (not a GLD code)"][0])
        self.assertNotIn("Other values (set by you)", rows)
        self.assertIn(f"{screen.marks['flag']} Unexpected educat7 values: 3 rows", lines)

    def test_a_directed_lstatus_route_outside_the_codes(self):
        import test_universe_block as universe
        screen = plan_page.Screen(say=lambda _line: None)
        proposal = universe.geo_lstatus()
        proposal["construction"]["routes"][0]["assign"]["value"] = 4
        result = universe.geo_result()
        result["summary"]["unexpected_rows"] = 2
        result["summary"]["distribution"][0]["rows"] -= 2
        marked = mark(copy.deepcopy(proposal), ("construction", "routes", 0))
        lines = review._number_lines(screen, marked, result, type_domain_record(0))
        text = "\n".join(lines)
        self.assertEqual(2, number_rows(lines)["Other values (set by you)"][0])
        self.assertNotIn("Unexpected", text)
        self.assertNotIn("not a GLD code", text)
        # With no mark, the line and its count stay.
        lines = review._number_lines(screen, proposal, result, type_domain_record(2))
        self.assertIn(f"{screen.marks['flag']} Unexpected labor-status values: 2 rows",
                      lines)
        self.assertNotIn("Other values (set by you)", "\n".join(lines))

    def test_directed_other_rows_reads_the_mark_and_the_checker(self):
        summary = {"unexpected_rows": 3}
        marked = mark(educat7(9), ROW0)
        self.assertEqual(2, review.directed_other_rows(marked, summary, type_domain_record(1)))
        # No mark, no type_domain finding, or a broken count gives 0, so the
        # card shows the rows as before.
        self.assertEqual(0, review.directed_other_rows(educat7(9), summary,
                                                       type_domain_record(1)))
        self.assertEqual(0, review.directed_other_rows(marked, summary, None))
        self.assertEqual(0, review.directed_other_rows(marked, summary, {"report": {
            "findings": [{"check": "type_domain", "status": "pass",
                          "metrics": {"affected_rows": True}}]}}))
        # The count never goes below 0.
        self.assertEqual(0, review.directed_other_rows(marked, summary, type_domain_record(5)))


# ---------------------------------------------------------------------------
# 9.2 items 7 and 9: the do-file notes (design sections 4.5 and 6.2)
# ---------------------------------------------------------------------------


class TheGoldenTests(unittest.TestCase):
    def test_a_block_with_no_mark_and_no_limitation_keeps_its_bytes(self):
        routes = catalog_tests.lstatus_routing()
        routes["limitations"] = []
        routes["status"] = "proposed"
        cases = {"fixed": (adapter_tests.constant(), {}),
                 "copy": (catalog_tests.age_exact(), {"raw_value": "numeric"}),
                 "recode": (adapter_tests.recode(), {"raw_value": "numeric"}),
                 "routes": (routes, {"q1": "numeric", "q2": "numeric"}),
                 "geo-recode": (geo.urban_recode(), {"Urban_Rural": "numeric"})}
        # CHANGED (2026-10-28, readable code): the goldens of the fixed value,
        # the copy and the recode are blocks of the compiled form, so these
        # three kinds render the compiled form (render_compiled). The other
        # two kinds keep their readable form. The test asserted the render
        # of before for all five. The plain blocks of the same three
        # fixtures have their own bytes in the golden
        # plain-writer-plain.json (test_plain_writer.py).
        compiled = {"fixed", "copy", "recode"}
        for kind, (proposal, types) in cases.items():
            with self.subTest(kind=kind):
                golden = (GOLDEN / f"notes-none-{kind}.do").read_bytes()
                write = adapter_tests.render_compiled if kind in compiled \
                    else adapter_tests.render
                rendered = write(proposal, column_types=types or None)
                self.assertEqual(golden, rendered.encode("utf-8"))
                self.assertEqual([], adapter._note_lines(proposal))


class TheNoteTests(unittest.TestCase):
    UNSAFE = ("The person said /// join, /* open, close */, `macro', $global "
              "and *</_educat7_> in one note.")

    def test_the_notes_come_first_and_fold_at_80_columns(self):
        # CHANGED (2026-10-27, do-file notes): a marked proposal gets only
        # the "Note:" lines of its limitations. The test asserted the line
        # "Coded by the reviewer (card talk of 2026-10-27, message 1):
        # OKUL_BITEN_K code 1 to 1." first, and the indexes of the block
        # follow. Owner, 2026-10-27: "Not say or log that it was done by me."
        proposal = mark(educat7(), ROW0)
        proposal["limitations"] = [{
            "affected_refs": [COLUMN],
            "issue": ("Code 7 of OKUL_BITEN_K joins two-year higher school and "
                      "university, so GLD code 6 is empty for this survey."),
            "needed_evidence": "A code list."}]
        lines = adapter._note_lines(proposal)
        self.assertEqual([
            "* Note: Code 7 of OKUL_BITEN_K joins two-year higher school and university, so",
            "*   GLD code 6 is empty for this survey."], lines)
        self.assertTrue(all(len(line) <= adapter.NOTE_WIDTH for line in lines))
        block = adapter_tests.render(proposal, column_types={COLUMN: "numeric"})
        body = block.splitlines()
        self.assertEqual("\t" + lines[0], body[1])
        self.assertEqual("\t" + lines[-1], body[2])
        self.assertNotIn("reviewer", block)

    def test_an_unsafe_limitation_becomes_a_safe_comment(self):
        # 9.2 item 9.
        proposal = educat7()
        proposal["limitations"] = [{"affected_refs": [], "issue": self.UNSAFE + "\x07",
                                    "needed_evidence": "None."}]
        lines = adapter._note_lines(proposal)
        joined = " ".join(lines)
        for token in ("//", "/*", "*/", "`", "$", "*<_", "_>", "\x07"):
            self.assertNotIn(token, joined.replace("* ", " ").replace("*   ", " "))
        self.assertTrue(all(line.startswith(("* ", "*   ")) for line in lines))
        # No word is lost: each unsafe text is a space, and the other words
        # of the note stay in order. "///" leaves one slash, and the tag
        # loses "_>", so it can be no block tag.
        self.assertEqual("Note: The person said / join, open, close , macro', global "
                         "and *</_educat7 in one note.",
                         " ".join(" ".join(line[2:].split()) for line in lines))

    def test_a_long_word_breaks_and_no_text_is_cut(self):
        proposal = educat7()
        word = "x" * 120
        proposal["limitations"] = [{"affected_refs": [], "issue": word,
                                    "needed_evidence": "None."}]
        lines = adapter._note_lines(proposal)
        self.assertGreater(len(lines), 1)
        self.assertEqual("Note: " + word,
                         "".join(line[len("* " if index == 0 else "*   "):]
                                 for index, line in enumerate(lines)))

    def test_each_kind_of_part_gives_no_line_of_its_own(self):
        # CHANGED (2026-10-27, do-file notes): the test was
        # test_each_kind_of_part_has_its_words. It asserted the words "the
        # construction; route 1 (employed); the binding of Q1." of the line
        # "Coded by the reviewer". That line is gone, so a mark of each kind
        # of part (the construction, a route, a question and its binding)
        # gives the same note lines as the proposal with no mark: the notes
        # of its limitations only. Owner, 2026-10-27: "Not say or log that
        # it was done by me."
        plain = catalog_tests.lstatus_routing()
        plain["construction"]["routes"][0]["label"] = "employed"
        proposal = mark(copy.deepcopy(plain), WHOLE,
                        ("construction", "routes", 0), ("questions", 0))
        self.assertEqual(adapter._note_lines(plain), adapter._note_lines(proposal))
        line = " ".join(adapter._note_lines(proposal))
        for words in ("reviewer", "the construction", "route 1", "the binding of Q1"):
            self.assertNotIn(words, line)


@unittest.skipUnless(os.environ.get("GLD_STATA_EXE"), "GLD_STATA_EXE is not configured")
class TheStataNoteTests(unittest.TestCase):
    """9.2 item 9: the block of a marked proposal with a planted unsafe
    limitation runs in Stata, as test_template_adapter_stata.py runs the
    other blocks. It runs only when GLD_STATA_EXE names Stata. CHANGED
    (2026-10-27, do-file notes): the block has no reviewer note now."""

    def test_a_block_with_unsafe_notes_runs_in_stata(self):
        proposal = mark(educat7(9), ROW0)
        proposal["limitations"] = [{"affected_refs": [], "issue": TheNoteTests.UNSAFE,
                                    "needed_evidence": "None."}]
        block = adapter_tests.render(proposal, column_types={COLUMN: "numeric"})
        text = ("clear all\nset more off\nclear\ninput OKUL_BITEN_K\n1\n2\n.\nend\n"
                + block + "assert educat7 == 9 in 1\nassert educat7 == 2 in 2\n"
                "assert missing(educat7) in 3\ndisplay \"NOTES_SMOKE_PASSED\"\n")
        with tempfile.TemporaryDirectory(prefix="gld-notes-") as directory:
            folder = Path(directory)
            dofile = folder / "notes.do"
            dofile.write_text(text, encoding="utf-8")
            subprocess.run([os.environ["GLD_STATA_EXE"], "-b", "do", str(dofile)],
                           cwd=folder, check=True, timeout=30, capture_output=True)
            log = folder / "notes.log"
            deadline = time.monotonic() + 15
            output = ""
            while time.monotonic() < deadline:
                if log.exists():
                    output = log.read_text(errors="replace")
                    if "\nNOTES_SMOKE_PASSED\n" in output or "end of do-file" in output:
                        break
                time.sleep(.1)
            self.assertIn("\nNOTES_SMOKE_PASSED\n", output, output[-6000:])


if __name__ == "__main__":
    unittest.main()
